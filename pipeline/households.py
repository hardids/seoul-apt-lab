"""Join residential household counts to stable Seoul transaction keys, never to map IDs."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
REGISTER = ROOT / 'households_reb.csv'
REVIEW = ROOT / 'households_review.csv'
KEY = ['자치구','법정동','단지명','지번','준공연도']
REGISTER_FIELDS = KEY + ['세대수','단지고유번호']
REVIEW_FIELDS = REGISTER_FIELDS + ['출처','링크','통합','비고']


def export_register(source, dest):
    """Extract only Seoul apartments from REB dataset 15106861. No network at build time."""
    rows = []
    with source.open(encoding='cp949', newline='') as f:
        for r in csv.DictReader(f):
            if r['단지종류'] != '1' or not r['주소'].startswith('서울특별시 '):
                continue
            _, gu, dong, lot = r['주소'].split()
            rows.append([gu,dong,r['단지명_공시가격'].strip(),lot,r['사용승인일'][:4],
                         r['세대수'].strip(),r['단지고유번호'].strip()])
    if len({r[0] for r in rows}) != 25 or len({r[-1] for r in rows}) != len(rows):
        raise ValueError('Incomplete or duplicate Seoul register')
    with dest.open('x', encoding='utf8', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(REGISTER_FIELDS)
        writer.writerows(sorted(rows))


def records(path, fields):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        if next(reader) != fields:
            raise ValueError('Unexpected household file format')
        for row in reader:
            if len(row) != len(fields) or not all(row[:6]) or not row[5].isdigit() or int(row[5]) < 1:
                raise ValueError(f'Invalid household row {reader.line_num}')
            yield (*row[:4],int(row[4])), int(row[5]), row[6:]


def parcel(key):
    gu,dong,_,lot,year = key
    lot = lot.replace('산 ','산').replace('블럭 ','BL-').replace('가 ','가-')
    return gu,dong,lot,year


def catalog(register=REGISTER, review=REVIEW):
    by_id, exact = {}, defaultdict(list)
    for key,count,(code,) in records(register, REGISTER_FIELDS):
        if not re.fullmatch(r'11\d{12}', code) or code in by_id:
            raise ValueError('Invalid REB complex ID')
        by_id[code] = key,count
        exact[key].append(code)
    checked = {}
    for key,count,(codes,label,url,group,note) in records(review, REVIEW_FIELDS):
        if key in checked or group not in ('','통합') or (group and not note):
            raise ValueError(f'Invalid household exception {key}')
        if codes:
            refs = codes.split()
            if (url or label or len(refs)!=len(set(refs)) or
                    any(parcel(by_id[code][0])!=parcel(key) for code in refs) or
                    sum(by_id[code][1] for code in refs)!=count):
                raise ValueError(f'REB evidence mismatch {key}')
            checked[key] = [count,codes]
        else:
            link = urlsplit(url)
            if not label or link.scheme!='https' or not link.hostname or link.username or link.password:
                raise ValueError(f'Invalid household source {key}')
            checked[key] = [count,label,url]
        if note or group:
            checked[key] = [count,codes or label,url,group,note]
    # An ambiguous key is deliberately absent unless reviewed, including split rental blocks.
    result = {key:[by_id[ids[0]][1],ids[0]] for key,ids in exact.items() if len(ids)==1}
    result.update(checked)
    return result


def build_households(apts,lookup=None):
    lookup = catalog() if lookup is None else lookup
    return {str(i):lookup[tuple(apt)] for i,apt in enumerate(apts) if tuple(apt) in lookup}


def coverage(data):
    counts = data['households']
    live = {str(row[0]) for row in data['live']}
    estimated = set(map(str,data['est']))
    return dict(complexes=len(live), matched=len(live & counts.keys()),
                grouped=sum(counts[i][3:4] == ['통합'] for i in live & counts.keys()),
                trades=sum(str(row[0]) in counts for row in data['live']),
                estimated=len(estimated & counts.keys()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=export_register.__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('dest', type=Path)
    args=parser.parse_args()
    export_register(args.source,args.dest)
