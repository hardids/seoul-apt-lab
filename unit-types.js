'use strict';
// These records never enter a build or travel to a server.
const noteStorageKey='seoulAptUnitNotesV1';
const validTypeNote=s=>typeof s==='string'&&s.length<=32&&/^[a-zA-Z0-9가-힣-]+(?: *\/ *[a-zA-Z0-9가-힣-]+)*$/.test(s);
const unitNotes=new Map();
try{
  for(const [key,value] of JSON.parse(localStorage.getItem(noteStorageKey)||'[]')){
    if(typeof key==='string'&&validTypeNote(value))unitNotes.set(key,value);
  }
}catch{}
const noteKey=(id,area)=>JSON.stringify([A[id],area]);
function unitNote(id,area){
  if(!unitNotes.size||unitRows(D.unitTypes,id,area).length)return '';
  return unitNotes.get(noteKey(id,area))||'';
}
function setUnitNote(id,area,text){
  const value=text.trim();
  if(value&&!validTypeNote(value))return '예시처럼 타입을 입력하세요. 여러 개는 / 로 구분합니다.';
  if(unitRows(D.unitTypes,id,area).length)return '자료가 있는 면적은 수정할 수 없습니다.';
  const key=noteKey(id,area);
  if(value)unitNotes.set(key,value);else unitNotes.delete(key);
  try{
    localStorage.setItem(noteStorageKey,JSON.stringify([...unitNotes]));
    return value?'이 브라우저에 저장했습니다.':'내 기록을 지웠습니다.';
  }catch{return '저장소를 사용할 수 없어 현재 창에서만 반영됩니다.'}
}
// A type is a display annotation. The raw numeric area still identifies a price.
function unitRows(catalog,id,area){
  if(!Number.isFinite(area)||area<=0)return [];
  const key=Math.round(area*1000);
  if(key/1000!==area)return [];
  return catalog?.byApt?.[id]?.[key] || [];
}
function apartmentAliases(catalog,id){
  const entries=catalog?.byApt?.[id];
  if(!entries)return [];
  const refs=new Set(Object.values(entries).flat().map(row=>row[2]));
  return [...new Set([...refs].filter(r=>r.startsWith('ref-')).map(r=>
    catalog.sources[r][1].replace(/ 공급면적별 평형 안내$| 전용면적별 타입 안내$| 전용 \d+㎡ 평형 안내$/,'')))];
}
function describeType(catalog,id,area){
  const rows=unitRows(catalog,id,area);
  const labels=[...new Set(rows.map(([label])=>label))].sort();
  const reference=rows.some(r=>r[2].startsWith('ref-'));
  const shared=rows.some(r=>catalog.sources[r[2]][3]);
  const prefix=reference?(catalog.sources[rows[0][2]][0]==='공급형 참고'?'참고 · 공급 ':'참고 · '):
    shared?'공통 공고 · ':'';
  const multiple=labels.length>1;
  const names=labels.map(x=>/^\d+$/.test(x)?x+'형':x);
  const title=names.join(' / ');
  const shortName=names.length>2?names[0]+' 외 '+(names.length-1)+'개':title;
  return {rows,labels,reference,prefix,multiple,title,shortName};
}
const sqmText=area=>area===Math.round(area*100)/100?area.toFixed(2):String(area);
function typeText(id,area,compact=false){
  const t=describeType(D.unitTypes,id,area);
  if(!t.title){
    const memo=unitNote(id,area);
    return memo?'내 기록 · '+memo:compact?'':'타입 미확인';
  }
  return t.prefix+(compact?t.shortName:t.title)+(t.multiple?' 후보':'');
}
function unitText(id,area,compact=false){
  const tag=typeText(id,area,compact);
  return sqmText(area)+'㎡'+(tag?' · '+tag:'');
}
function typeMarkup(id,area,compact=false){
  const t=describeType(D.unitTypes,id,area);
  if(!t.title)return unitNote(id,area)?'<span class="ut personal">'+esc(typeText(id,area))+'</span>':
    '<span class="ut unknown">미확인</span>';
  const label=t.prefix+(compact?t.shortName:t.title);
  return '<span class="ut '+(t.reference?'reference':t.multiple?'multi':'match')+
    '" title="'+esc(typeText(id,area))+'">'+esc(label)+(t.multiple?'<small> 후보</small>':'')+'</span>';
}
function typeCell(id,area){
  return '<td class="utCell"><span>'+sqmText(area)+'</span> '+typeMarkup(id,area,true)+'</td>';
}
function unitButton(id){
  return '<button class="more utLink" data-unit-types="'+id+'">면적별 타입과 근거'+icon('right')+'</button>';
}
function unitCoverage(rows,catalog){
  let total=0,notice=0,reference=0,letter=0,multiple=0;
  for(const [id,,area] of rows){
    total++;
    const hits=unitRows(catalog,id,area);
    if(!hits.length)continue;
    if(hits[0][2].startsWith('ref-'))reference++;else notice++;
    if(hits.some(([label])=>/[a-z]/i.test(label)))letter++;
    if(new Set(hits.map(r=>r[0])).size>1)multiple++;
  }
  return {total,notice,reference,letter,multiple};
}
function unitCoverageText(){
  if(!D.live?.length)return '';
  const c=unitCoverage(D.live,D.unitTypes), matched=c.notice+c.reference;
  const old=unitCoverage(D.live.filter(([id])=>A[id][4]>0&&A[id][4]<2020),D.unitTypes);
  const before=old.total?'<p>2020년 이전 준공 단지에서는 거래 '+num(old.total)+'건 중 '+
    num(old.notice+old.reference)+'건('+((old.notice+old.reference)*100/old.total).toFixed(2)+'%)에 명칭을 표시합니다.</p>':'';
  return '<details class="utGuide utCoverage"><summary>서울 실거래 타입 연결률 '+
    (100*matched/c.total).toFixed(2)+'%</summary><p>최근 365일 거래 '+num(c.total)+'건 중 '+
    num(matched)+'건에 명칭을 표시합니다. 청약홈 공고 '+num(c.notice)+'건, 참고 평형 '+num(c.reference)+
    '건입니다.</p>'+before+'<p>영문자가 포함된 거래는 '+num(c.letter)+'건이고, 후보가 여러 개인 거래는 '+
    num(c.multiple)+'건입니다. 두 집계는 겹칠 수 있습니다. 개인 기록은 제외했습니다.</p></details>';
}
function typeHelp(){
  return '<h3>전용면적과 타입</h3><p>한국부동산원 청약홈의 아파트·도시형생활주택 분양 자료와 무순위·재공급 공고에서 같은 단지의 주택형을 찾습니다. 서울시 실거래 자료에 맞춰 공고 면적의 소수 셋째 자리까지 대조합니다. 이름이 비슷한 단지나 가까운 면적으로 대신하지 않습니다.</p>'+
    '<p>숫자로만 된 주택형은 별도 문자가 없습니다. 같은 면적에 여러 타입이 있으면 후보를 모두 보여 줍니다. 공고에는 일부 세대만 포함될 수 있어 한 가지 이름이 표시되어도 동·호수별 타입은 확정할 수 없습니다.</p>'+
    '<p>‘참고’는 단지 평면도, 서울시 공급 안내, 부동산지인·알동산 등의 명칭입니다. ‘공급’은 공급면적 기준의 이름이라 전용면적과 숫자가 다를 수 있습니다. 단지의 지번과 전용면적을 확인하고, 대표 지번이 다르면 <a href="https://www.data.go.kr/data/15106861/fileData.do" target="_blank" rel="noopener noreferrer">한국부동산원 단지 식별정보</a>의 도로명주소나 세대수 등과 대조합니다.</p>'+
    '<p>‘미확인’은 연결할 자료가 없다는 뜻입니다. ‘내 기록’은 이 브라우저에 직접 입력한 값입니다. 타입은 학습이나 가격 산출에 쓰지 않습니다.</p>';
}
function typeEvidence(id,area){
  const t=describeType(D.unitTypes,id,area);
  if(!t.rows.length)return '<p class="utHint">이 면적과 일치하는 타입 자료가 없습니다.</p>';
  const bySource=new Map();
  for(const [label,official,ref] of t.rows){
    const key=ref+'|'+official;
    if(!bySource.has(key))bySource.set(key,{labels:[],official,ref});
    bySource.get(key).labels.push(label);
  }
  const lines=[...bySource.values()].map(({labels,official,ref})=>{
    const [kind,title,link,shared,check,guide]=D.unitTypes.sources[ref];
    const provider=link.startsWith('https://www.aldongsan.com/')?'알동산 · ':
      link.startsWith('https://aptgin.com/')?'부동산지인 · ':'';
    const source=ref.startsWith('ref-')?provider+(guide?'전용면적 확인':title):kind+' · 공고 '+ref;
    const note=check?'<small>'+esc(check)+'</small>':'';
    const typeLink=guide?'<a target="_blank" rel="noopener noreferrer" href="'+esc(guide[1])+'">'+
      esc(guide[0])+' ↗</a> ':'';
    return '<li><b>'+esc(labels.join(' / '))+'</b> 전용 '+esc(official.replace(/0+$/,'').replace(/\.$/,''))+
      '㎡ '+typeLink+'<a target="_blank" rel="noopener noreferrer" href="'+esc(link)+'" title="'+esc(title)+'">'+
      esc(source)+' ↗</a>'+note+(shared?'여러 단지에 연결된 공고입니다. 단지별 구성은 다를 수 있습니다.':'')+'</li>';
  });
  return '<ul class="utRefs">'+lines.join('')+'</ul>';
}
function calculatorType(id,area){
  const t=describeType(D.unitTypes,id,area);
  const note=t.multiple?'같은 면적에 여러 타입이 있습니다. 이 가격은 해당 면적과 층 구간에 공통으로 적용됩니다.':
    t.reference?'별도 평형 안내에 쓰인 참고 명칭입니다.':unitNote(id,area)?'내 기록은 직접 입력한 타입입니다. 가격은 면적과 층 구간을 기준으로 합니다.':
    !t.title?'타입 미확인 · 전용면적과 층 구간으로 가격을 확인할 수 있습니다.':'';
  return '<div class="utCalc">'+(note?'<p>'+note+'</p>':'')+
    (t.rows.length?'<details><summary>타입 근거 보기</summary>'+typeEvidence(id,area)+'</details>':'')+
    unitButton(id)+'</div>';
}
function typeDirectory(initial='',verifiedOnly=false){
  modal('타입 찾기','<label class="utSearch">단지명 또는 지역<input class="field" type="search" id="utQuery" placeholder="예시  힐스테이트세운센트럴" autocomplete="off"></label>'+
    '<div class="between utTools"><label><input id="utKnown" type="checkbox"> 타입 자료 있는 단지만</label><small id="utCount" aria-live="polite"></small></div>'+
    '<div class="searchlist utResults" id="utList"></div><button id="utNext" class="more">더 보기'+icon('right')+'</button>'+
    unitCoverageText()+'<details class="utGuide"><summary>타입을 구분하는 기준</summary>'+typeHelp()+'</details>');
  const input=$('utQuery'), list=$('utList'), next=$('utNext'), known=$('utKnown');
  input.value=initial;known.checked=verifiedOnly;
  let found=[],offset=0;
  function more(){
    const batch=found.slice(offset,offset+60);
    list.insertAdjacentHTML('beforeend',batch.map(id=>{
      const [g,d,n,b]=A[id], has=D.unitTypes?.byApt?.[id];
      return '<button class="row" data-unit-types="'+id+'"><span class="name">'+esc(n)+'<small>'+
        esc(g+' '+d+' '+b)+' · '+householdText(id)+'</small>'+subwayRow(id)+'</span><small class="utResult">'+(has?'면적별 보기':'미확인')+'</small>'+icon('right')+'</button>';
    }).join(''));
    offset+=batch.length;
    next.hidden=offset>=found.length;
  }
  function search(){
    found=match(input.value).filter(id=>!known.checked||D.unitTypes?.byApt?.[id]);
    found.sort((a,b)=>Number(!!D.unitTypes?.byApt?.[b])-Number(!!D.unitTypes?.byApt?.[a]));
    offset=0;list.scrollTop=0;
    $('utCount').textContent=num(found.length)+'개 단지';
    list.innerHTML=found.length?'':'<p class="empty">검색어 또는 타입 조건을 바꿔 보세요.</p>';
    more();
  }
  input.oninput=known.onchange=search;next.onclick=more;
  input.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)list.querySelector('button')?.click()};
  search();input.focus();
}
function noteForm(missing){
  if(!missing.length)return '';
  return '<details class="utGuide utNote"><summary>미확인 타입 직접 기록</summary>'+
    '<p>이 브라우저에서만 보입니다. 같은 면적의 모든 거래에 표시되므로 여러 후보는 / 로 구분하세요.</p>'+
    '<form id="utNoteForm"><label>전용면적<select class="field" id="utNoteSize">'+
    missing.map(a=>'<option value="'+a+'">'+sqmText(a)+'㎡</option>').join('')+'</select></label>'+
    '<label>타입<input class="field" id="utNoteValue" placeholder="예시  84A / 84B" maxlength="32" autocomplete="off"></label>'+
    '<button class="more" type="submit">저장</button><button class="more" type="button" id="utNoteClear">지우기</button></form>'+
    '<p role="status" id="utNoteResult"></p></details>';
}
function typeDetail(id,queryText=$('utQuery')?.value||'',knownOnly=$('utKnown')?.checked||false){
  const [gu,dong,name,lot,year]=A[id];
  const live=liveGroups.get(id)||[], past=histGroups.get(id)||[];
  const counts=by(live,r=>r[2]), estimated=new Set((E[id]||[]).map(r=>r[0]));
  const sizes=new Set([...counts.keys(),...past.map(r=>r[2]),...estimated]);
  const refs=D.unitTypes?.byApt?.[id]||{};
  for(const [k,rows] of Object.entries(refs)){
    // A multi-site notice does not establish which sizes exist on each site.
    if(rows.some(r=>!D.unitTypes.sources[r[2]][3]))sizes.add(Number(k)/1000);
  }
  const areas=[...sizes].sort((a,b)=>a-b);
  const searchUrl=area=>'https://search.naver.com/search.naver?query='+
    encodeURIComponent([gu,dong,name,'평면도','전용면적',area?sqmText(area)+'㎡':''].join(' ').trim());
  const observed=areas.filter(a=>counts.has(a)||estimated.has(a));
  const other=areas.filter(a=>!counts.has(a)&&!estimated.has(a));
  const table=items=>'<ul class="utLines">'+items.map(area=>{
    const t=describeType(D.unitTypes,id,area);
    const count=counts.get(area)?.length||0;
    const label=t.title?typeMarkup(id,area):(unitNote(id,area)?typeMarkup(id,area):'<span class="ut unknown">타입 미확인</span>')+
      '<a class="utLookup" target="_blank" rel="noopener noreferrer" href="'+searchUrl(area)+
      '" aria-label="'+sqmText(area)+'제곱미터 평면도 검색">평면도 검색 ↗</a>';
    const price=estimated.has(area)?'<button class="more" data-unit-price="'+id+'" data-sqm="'+area+
      '" aria-label="'+sqmText(area)+'제곱미터 예측가 보기">예측가'+icon('right')+'</button>':'';
    const info=t.rows.length?'<details class="utWhy"><summary aria-label="'+sqmText(area)+'제곱미터 타입 근거">'+
      label+'</summary>'+typeEvidence(id,area)+'</details>':label;
    const caption=count?'거래 '+count+'건':past.some(r=>r[2]===area)?'과거 거래':'공고 면적';
    const printed=caption==='공고 면적'&&new Set(t.rows.map(r=>r[1])).size===1?sqmText(Number(t.rows[0][1])):sqmText(area);
    return '<li class="utLine"><div><b>'+printed+'㎡</b><small>'+caption+
      '</small></div><div>'+info+'</div>'+price+'</li>';
  }).join('')+'</ul>';
  const examples=areas.filter(a=>unitRows(D.unitTypes,id,a).length).length;
  const missing=areas.filter(a=>!unitRows(D.unitTypes,id,a).length);
  const note=examples?(areas.some(a=>describeType(D.unitTypes,id,a).reference)?
    '참고 명칭은 평면도나 평형 안내를 따릅니다. ‘공급’은 공급면적을 기준으로 붙인 이름입니다.':
    '분양 공고에 나온 타입입니다. 같은 면적에 여러 후보가 있으면 계약한 세대의 타입을 특정할 수 없습니다.')+
    ' 타입을 누르면 출처와 원래 면적이 보입니다.':
    '이 단지의 타입 자료는 아직 없습니다. 면적별로 평면도를 검색해 보세요.';
  modal('전용면적별 타입','<button id="utBack" class="back">'+icon('back')+'다른 단지 찾기</button>'+
    '<h2>'+esc(name)+'</h2><p>'+esc([gu,dong,lot].join(' '))+'</p>'+householdFacts(id)+subwayFacts(id)+
    apartmentAliases(D.unitTypes,id).filter(n=>n!==name).map(n=>'<p>평형 안내 명칭 · '+esc(n)+'</p>').join('')+
    '<div class="utIntro"><p>'+note+'</p></div>'+noteForm(missing)+
    '<div class="utHead"><b>전용면적</b><b>타입</b><b>가격</b></div>'+table(observed.length?observed:other)+
    (observed.length&&other.length?'<details class="utGuide"><summary>과거 거래·공고에만 있는 면적 '+other.length+'개</summary>'+table(other)+'</details>':'')+
    '<p class="utFoot">거래 수는 최근 365일 기준입니다. 과거 거래 또는 공고에만 있는 면적도 표시합니다.</p>'+
    '<details class="utGuide"><summary>표시 기준과 자료 범위</summary>'+typeHelp()+'</details>'+
    '<div class="between utActions"><button id="utOpen" class="more">단지 상세 보기'+icon('right')+'</button>'+
    '<a target="_blank" rel="noopener noreferrer" href="'+searchUrl()+'">단지 평면도 검색 ↗</a></div>');
  $('utBack').onclick=()=>typeDirectory(queryText,knownOnly);
  if(missing.length){
    const form=$('utNoteForm'), size=$('utNoteSize'), field=$('utNoteValue');
    size.onchange=()=>{
      field.value=unitNote(id,+size.value);
      $('utNoteClear').disabled=!field.value;
      $('utNoteResult').textContent='';
    };
    size.onchange();
    function save(value){
      const selected=size.value, msg=setUnitNote(id,+selected,value);
      if(value.trim()&&!validTypeNote(value.trim())){
        $('utNoteResult').textContent=msg;
        return;
      }
      render();
      typeDetail(id,queryText,knownOnly);
      $('utNoteForm').parentElement.open=true;
      $('utNoteSize').value=selected;
      $('utNoteSize').onchange();
      $('utNoteResult').textContent=msg;
      $('utNoteValue').focus();
    }
    form.onsubmit=e=>{e.preventDefault();if(field.value.trim())save(field.value)};
    $('utNoteClear').onclick=()=>save('');
  }
  $('utOpen').onclick=()=>{clearFilters(id);districtMode=false;model=E[id]?6:liveGroups.has(id)?4:5;openApt(id,true)};
}
