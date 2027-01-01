"""Optional R-ONE sales commentary. Retain verified places and categories only."""
from collections import defaultdict
from datetime import date
from io import BytesIO
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

PRESS = 'https://www.reb.or.kr/r-one/portal/bbs/pres/'
KINDS = ('역세권', '대단지', '중소형', '소형', '대형', '재건축', '신축', '구축', '주요 단지')
TITLE = re.compile(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일\s*기준\s*주간\s*아파트\s*가격\s*동향')
MENTION = re.compile(r'([가-힣]+구)\s*\(\s*([+-]?\d+\.\d{2})\s*%\s*\)[은는]\s*')
PLACES = re.compile(r'([가-힣0-9]+(?:·[가-힣0-9]+)*동)\s*([^,]{0,35}?)(?:위주|중심)')


def source(seq):
    return PRESS + 'selectBulletinPage.do?bbsCd=PRES&seq=' + str(int(seq))


def select(items, ref, published):
    for item in items:
        match = TITLE.fullmatch(item['bbsTit'].strip())
        if (match and date(*map(int, match.groups())).isoformat() == ref
                and item['userDttm'] == published and item['bbsCd'] == 'PRES'):
            return int(item['seq'])
    return None


def get(endpoint, **params):
    url = PRESS + endpoint + '.do?' + urlencode(dict(bbsCd='PRES', **params))
    with urlopen(Request(url, headers={'User-Agent': 'SeoulAptLab/1.0 (+https://github.com/hardids/seoul-apt-lab)'}),
                 timeout=10) as response:
        raw = response.read(5_000_001)
        if not response.url.startswith(PRESS) or len(raw) > 5_000_000:
            raise ValueError('Unexpected R-ONE response')
        return raw


def paragraphs(blob):
    # Do not unpack the HWPX, execute anything in it, or read embedded links.
    with ZipFile(BytesIO(blob)) as doc:
        part = doc.getinfo('Contents/section0.xml')
        if part.file_size > 6_000_000:
            raise ValueError('Oversized bulletin')
        xml = doc.read(part)
    if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper():
        raise ValueError('Unexpected XML declaration')
    root = ET.fromstring(xml)
    for item in root.iterfind('.//{*}p'):
        line = ''.join(t.text or '' for t in item.findall('./{*}run/{*}t'))
        yield ' '.join(line.split()).replace('−', '-')


def known_places(apts):
    known = defaultdict(set)
    for gu, dong, *_ in apts:
        known[gu].add(dong)
    return known


def parse(lines, known, changes):
    """Only accept named dongs in the two Seoul paragraphs of the sales section."""
    sales = seoul = False
    result = {}
    for line in lines:
        if '주간 아파트 전세가격 동향' in line:
            break
        if '주간 아파트 매매가격 동향' in line:
            sales = True
        if not sales:
            continue
        if '[서울' in line and '→' in line:
            seoul = True
            continue
        if not seoul:
            continue
        if '[인천' in line or '전세가격' in line:
            break
        if not re.match(r'^-\s*\(강(?:북\s*14|남\s*11)개구\s*:', line):
            continue
        mentions = list(MENTION.finditer(line))
        for i, m in enumerate(mentions):
            gu, rate = m.groups()
            if gu not in changes or not changes[gu] or float(rate) != changes[gu]:
                continue
            part = line[m.end():mentions[i+1].start() if i+1 < len(mentions) else None]
            found = PLACES.match(part)
            if not found:
                continue
            names = [d if d in known[gu] else d+'동' for d in found[1].split('·')]
            if len(names) > 4 or not set(names).issubset(known[gu]):
                continue
            kind = next((k for k in KINDS if k in found[2]), '')
            result[gu] = dict(dongs=names, kind=kind)
    return result


def collect(ref, published, apts, changes):
    try:
        entries = json.loads(get('searchBulletin', page=1, rows=15, listSubCd='PRES01'))['data']
        seq = select(entries, ref, published)
        if not seq:
            return None
        detail = json.loads(get('selectBulletin', seq=seq))['data']
        if select([detail], ref, published) != seq:
            return None
        files = [f for f in detail['files'] if f['fileExt'].lower() == 'hwpx'
                 and int(f['seq']) == seq and ref.replace('-', '') in f['viewFileNm']]
        if len(files) != 1:
            return None
        blob = get('downloadAttachFile', seq=seq, fileSeq=int(files[0]['fileSeq']))
        facts = parse(paragraphs(blob), known_places(apts), changes)
        return dict(seq=seq, ref=ref, published=published, places=facts)
    except Exception as exc:
        # Unavailable or reformatted press notes cannot delay the verified transaction feed.
        print('R-ONE commentary omitted:', type(exc).__name__)
        return None
