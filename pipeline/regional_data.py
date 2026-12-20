"""Monthly published regional series, separate from current-price features."""
from io import BytesIO
import datetime as dt
import json
import re

REB = 'https://www.reb.or.kr/r-one/portal/bbs/rpt/'
MOLIT = 'https://stat.molit.go.kr/portal/'
CITY = 'https://stat.eseoul.go.kr/statHtml/'
TABLE = 'DT_201004_O020016_2020'


def period(asof, lag=3):
    # At a January forecast origin, use October. Leave two full months for release.
    year, month = divmod((asof//10000)*12+asof//100%100-1-lag,12)
    return str(year*100+month+1)


def xlsx(blob, key, limit=None):
    from openpyxl import load_workbook
    book=load_workbook(BytesIO(blob),read_only=True,data_only=True)
    try:
        sheet=next(t for t in book if key in t.title)
        return list(sheet.iter_rows(max_row=limit,values_only=True))
    finally:
        book.close()


def prices(blob, names):
    rows=xlsx(blob,'매매가격대비전세가격_아파트')
    cols={str(label).strip()+'구':i+1 for i,label in enumerate(rows[1])
          if label and str(rows[4][i]).startswith('11') and str(label).strip()+'구' in names}
    if sorted(cols)!=names or any('평균' not in rows[3][j] for j in cols.values()):
        raise ValueError('Unexpected REB region or ratio')
    out={}
    for row in rows[6:]:
        day=row[0]
        if not isinstance(day,dt.date):
            continue
        vals=[round(float(row[cols[gu]]),4) for gu in names]
        if not all(10<x<110 for x in vals):
            raise ValueError('Unexpected apartment deposit ratio')
        out[str(day.year*100+day.month)]=vals
    return out


def unsold(blob, names, vintage=None):
    rows=xlsx(blob,'시군구별',32)
    head=next(i for i,row in enumerate(rows) if row[0]=='서울' and row[1]=='계')
    lookup={r[1].strip():r for r in rows[head+1:head+26]}
    if sorted(lookup)!=names:
        raise ValueError('Unexpected MOLIT area')
    series={}
    for j,v in enumerate(rows[head-1]):
        yearmonth=re.fullmatch(r"\s*'?(\d{2})\.(\d{1,2})\s*",str(v))
        if not yearmonth:
            continue
        y,m=map(int,yearmonth.groups())
        # One numeric cell in the 2016 sheet lost the trailing zero in October.
        if vintage==2016 and y==16 and m==1 and '201601' in series and '201609' in series:
            m=10
        if (vintage and y+2000!=vintage) or y<13 or not 1<=m<=12:
            continue
        values=[lookup[gu][j] for gu in names]
        numbers=[0 if str(x).strip() in ('-','None','') else int(x) for x in values]
        if sum(numbers)!=rows[head][j] or min(numbers)<0:
            raise ValueError(('MOLIT totals differ',v,sum(numbers),rows[head][j]))
        series[str(200000+y*100+m)]=numbers
    return series


def movement(result,names):
    html=result['result'][0]
    rows=[' '.join(re.sub(r'<[^>]*>',' ',r.replace('&nbsp;','')).split())
          for r in re.findall(r'<tr\b.*?</tr>',html,re.S)]
    months=[y+m for y,m in re.findall(r'(\d{4})\.\s*(\d{2})',rows[0])]
    if not months or not re.search('총전입.*총전출',rows[2]) or '순이동' not in rows[1]:
        raise ValueError('Unexpected Seoul movement dimensions')
    values={}
    for row in rows[-26:]:
        parts=row.replace('합계 소계','서울').replace(',','').split()
        values[parts[0]]=[int('0' if x=='-' else x) for x in parts[1:]]
    if sorted(values)!=sorted([*names,'서울']):
        raise ValueError('Unexpected migration keys')
    series={}
    for j,ym in enumerate(months):
        items=[values[g][3*j:3*j+3] for g in names]
        if (any(a-b!=net for a,b,net in items)
                or list(map(sum,zip(*items)))!=values['서울'][3*j:3*j+3]):
            raise ValueError(('Migration mismatch',ym))
        series[ym]=[r[:2] for r in items]
    return series


def movement_form(template, months):
    """Replicate the public table selection for all districts, both sexes."""
    form=template.split('id="ParamInfo"')[1].split('</form>')[0]
    fields={}
    for tag in re.findall('<input[^>]*>',form):
        attrs=dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"',tag))
        if 'name' in attrs and attrs['name']!='enableWeight':
            fields[attrs['name']]=attrs.get('value','')
    ids=re.findall(r'defaultTempClass.push\("A\^2#(\d+)"\)',template)
    if fields['tblId']!=TABLE or len(set(ids))!=25:
        raise ValueError('Unexpected movement table')
    req=[dict(targetId='PRD',targetValue='',prdValue='M,'+','.join(months)+',@')]
    for item,values in [('ITM_ID',['T001']),('OV_L1_ID',['001',*ids]),
                        ('OV_L2_ID',['001001','001002','004'])]:
        req.extend(dict(targetId=item,targetValue=v,prdValue='') for v in values)
    axes=[dict(objVarId=x,ovlSn=str(i+1)) for i,x in enumerate('AB')]
    fields.update(fieldList=json.dumps(req,separators=(',',':')),rowAxis='A',colAxis='TIME,B,ITEM',
                  itemChkLi='T001',reqCellCnt=str(78*len(months)),viewKind='1',funcPrdSe='M',
                  selectAllFlag='N',isFirst='N',classAllArr=json.dumps(axes),classSet=json.dumps(
                  [dict(a,visible='true') for a in axes]),dimCo='936',itemMultiply='1',
                  maxCellOver='N',selectTimeRangeCnt=str(len(months)))
    return fields


def download(session, fetch, key, names, months):
    if key=='flow':
        html=fetch(session,CITY+'statHtml.do',dict(conn_path='I2',orgId=201,tblId=TABLE)).decode()
        result=session.post(CITY+'html.do',data=movement_form(html,months),timeout=(12,90))
        result.raise_for_status()
        return movement(result.json(),names)
    if key=='ratio':
        params=dict(bbsCd='RPT',seq=3267)
        article=json.loads(fetch(session,REB+'selectBulletin.do',params))['data']
        file=next(f for f in article['files'] if f['fileExt']=='xlsx'
                  and f['viewFileNm'].strip().endswith('전국주택가격동향조사 시계열(신)'))
        return prices(fetch(session,REB+'downloadAttachFile.do',
                            dict(params,fileSeq=file['fileSeq'])),names)
    page=fetch(session,MOLIT+'cate/statMetaView.do',dict(hRsId=32)).decode()
    source=next((a,b) for a,b in re.findall(
        r"downFile\('([^']+)','([^']+)','/stat_file/','IfrFile'",page)
        if '미분양주택현황' in a and a.endswith('.xlsx'))
    return unsold(fetch(session,MOLIT+'common/downLoadFile.do',
                  dict(oFileName=source[0],rFileName=source[1],midpath='/stat_file/')),names)


def collect(session, fetch, seed, districts, asof):
    """Append missing published months only. Never substitute a later observation."""
    names=sorted(districts)
    if seed.get('names')!=names:
        return {}
    out={'names':names}
    for k in ('flow','ratio','stock'):
        series=out[k]=dict(seed[k])
        missing=[period(asof,j) for j in range(15,2,-1) if period(asof,j) not in series]
        if not missing:
            continue
        try:
            update=download(session,fetch,k,names,missing)
            extra={m:update[m] for m in missing}
            series.update(extra)
        except Exception as exc:
            print('Regional source unavailable',k,type(exc).__name__,flush=True)
    return out
