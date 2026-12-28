'use strict';
const $=id=>document.getElementById(id),geo=null;
const shapes={
 train:'M5 16V6q0-3 3-3h8q3 0 3 3v10q0 2-2 2H7q-2 0-2-2z M5 7h14M5 12h14M12 7v5 M8 15h.3M16 15h-.3 M9 18l-3 3M15 18l3 3',
 search:'M16 16l5 5 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0',
 pin:'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 calendar:'M6 5h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V8q0-3 3-3 M3 10h18 M8 3v4m8-4v4',
 reset:'M3 4v6h6 M3 10a9 9 0 1 1 1 7',
 heart:'M12 21 3.6 12.5C-2 6.5 6.5-1 12 6c5.5-7 14 .5 8.4 6.5Z',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v6M12 7v.5',
 plus:'M5 12h14M12 5v14', minus:'M5 12h14',fit:'M4 9V4h5M15 4h5v5M4 15v5h5M15 20h5v-5',
 x:'M5 5l14 14M5 19 19 5',right:'M9 5l7 7-7 7',back:'M15 5l-7 7 7 7',map:'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15m6-12v15'
};
const icon=k=>'<i><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+shapes[k]+'"/></svg></i>';
document.querySelectorAll('[data-i]').forEach(i=>i.outerHTML=icon(i.dataset.i));
const centers={'도봉구':[453,83],'은평구':[280,181],'동대문구':[482,256],'동작구':[322,415],'금천구':[240,500],'구로구':[155,432],'종로구':[357,248],'강북구':[415,141],'중랑구':[553,224],'강남구':[480,405],'강서구':[118,306],'중구':[399,299],'강동구':[636,317],'광진구':[538,323],'마포구':[250,303],'관악구':[318,489],'서초구':[428,469],'성북구':[424,216],'노원구':[526,116],'송파구':[583,410],'성동구':[466,318],'서대문구':[300,265],'양천구':[170,385],'영등포구':[252,377],'용산구':[369,355]};
const colors=['#dceaff','#b5d2ff','#81b0ff','#457ff2','#214ed0'];
const gus=Object.keys(centers).sort(),months=[2511,2512,...Array.from({length:10},(_,i)=>2601+i)];
const num=n=>Math.round(n).toLocaleString('ko-KR'),money=n=>{if(n==null)return '—';let a=Math.round(n),w=a%10000;return (a>=10000?Math.floor(a/10000)+'억':'')+(w?(a>=10000?' ':'')+num(w)+'만':'')},short=n=>n==null?'—':(n/10000).toFixed(1)+'억',ym=n=>'20'+String(n).slice(0,2)+'.'+String(n).slice(2,4),date=n=>ym(n)+'.'+String(n).slice(4,6);
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const median=a=>{if(!a.length)return null;a.sort((a,b)=>a-b);let j=a.length>>1;return a.length%2?a[j]:(a[j-1]+a[j])/2},med=(a,k)=>median(a.map(r=>r[k]));
const by=(a,fn)=>{let o=new Map;for(let r of a){let k=fn(r);if(!o.has(k))o.set(k,[]);o.get(k).push(r)}return o};
const opt=(v,l)=>'<option value="'+v+'">'+esc(l)+'</option>',dots='<div class="tags"><span><b class="dot"></b>AI 예측가</span><span><b class="dot green"></b>실거래가</span></div>';
let A,H,E,D,liveGroups,histGroups,groups,order,terms,model=4,apt=null,filtered,local,ranked,zoom=1,dx=0,dy=0,drag,blockClick=false,timer;
let fav=new Set;
try{fav=new Set(JSON.parse(localStorage.getItem('seoulFav202610')||'[]'))}catch{}
function toast(s){clearTimeout(timer);$('message').textContent=s;$('message').hidden=false;timer=setTimeout(()=>$('message').hidden=true,2900)}
function modal(t,s){$('dt').textContent=t;$('content').innerHTML=s;if(!$('overlay').open)$('overlay').showModal();$('overlay').scrollTop=0}
function safeStored(k){try{return localStorage.getItem(k)}catch{return null}}
function toggleFav(id){fav.has(id)?fav.delete(id):fav.add(id);try{localStorage.setItem('aptFavKeys',JSON.stringify([...fav].map(i=>JSON.stringify(A[i]))))}catch{toast('이 창에서만 관심 단지를 저장합니다.')};$('likesN').textContent=fav.size||'';side()}
const norm=s=>s.toLowerCase().replace(/[^가-힣a-z0-9]/g,'');
function match(s,calc=false){let q=norm(s);return order.filter(id=>(!calc||E[id])&&(!q||terms[id].includes(q)||norm(A[id][2]).includes(q)))}
function item(id,action='open'){let [g,d,n,b]=A[id];return '<button class="row" data-'+action+'="'+id+'"><span class="name">'+esc(n)+'<small>'+esc(g+' '+d+' '+b)+' · '+complexFacts(id)+'</small>'+subwayRow(id)+'</span>'+icon('right')+'</button>'}
function query(){
 let q=norm($('query').value);$('clear').hidden=!$('query').value;$('matches').hidden=!q;if(!q)return;
 const constrained=Object.values(rangeFilters).some(Boolean);
 let list=gus.filter(g=>g.includes(q)).map(g=>'<button class="row" data-gu="'+g+'">'+icon('pin')+g+' 전체</button>').join('')+match(q).filter(id=>!constrained||values.has(id)).slice(0,50).map(id=>item(id)).join('');
 $('matches').innerHTML=list||'<p class="empty">'+(constrained?'검색어와 필터 조건에 맞는 단지가 없습니다.':'일치하는 단지가 없습니다.')+'</p>'
}
function clearSearch(){$('query').value='';query()}
const filterIds=['gu','period'];
function clearFilters(forId=null){
 resetRanges(forId);
 for(const k of filterIds)$(k).value='';
 delete $('period').dataset.savedMonth;
 apt=null;clearSearch()
}
function jump(){if(innerWidth<=920)$('side').scrollIntoView({block:'start'})}
function setMode(m,months=0){
 const priorId=apt,previous=model===6?chosen.get(apt):null;
 horizon=m===6&&D.meta?.outlook?.periods?.[months]?months:0;
 districtMode=m===7;
 model=districtMode?6:m;
 
 if(model===6&&apt!=null&&!E[apt]){model=liveGroups.has(apt)?4:5;toast('추정 자료가 없어 거래 내역을 표시합니다.')}
 refreshScope();
 if(priorId!=null&&apt==null)toast('선택한 단지가 이 시점의 조회 조건을 벗어났습니다.');
 else if(previous&&model===6&&rangeFilters.budget){
  const next=chosen.get(apt);
  if(next&&(next[0]!==previous[0]||next[1]!==previous[1]))
   toast('예산에 맞춰 대표 면적 또는 층 구간이 바뀌었습니다.');
 }
}
function openApt(id,fromSearch=false,keep=false){
 $('overlay').close();clearSearch();
 if(fromSearch){
  if(model===6&&!E[id]){model=liveGroups.has(id)?4:5;toast('추정 자료가 없어 거래 내역을 표시합니다.')}
  if(model===4&&!liveGroups.has(id))model=5;else if(model===5&&!histGroups.has(id))model=4;
  if(!values.has(id))clearFilters(id);
  $('gu').value=A[id][0]
 }
 apt=id;render();focusUnit(id,keep);jump()
}
function district(g){apt=null;$('gu').value=g;clearSearch();render();focusArea(g);focusFilteredResults()}
function render(){
 periods();groups=model===5?histGroups:liveGroups;
 const gu=$('gu').value;
 renderRangeButtons();
 for(const k of filterIds)$(k).parentNode.classList.toggle('active',!!$(k).value&&$(k).value!=='dec');
 chosen.clear();
 filtered=[];
 if(model===6){
  visitMatches(rangeFilters,(id,u)=>{
   const best=chosen.get(id);
   if(!best||u[2]>best[2]||u[2]===best[2]&&u[4]>best[4])chosen.set(id,u);
  });
  filtered=D.live.filter(r=>chosen.has(r[0])&&inRange(r[2],rangeFilters.area));
 }else{
  visitMatches(rangeFilters,(_,row)=>filtered.push(row));
 }
 if(apt!==null&&!(model===6?chosen.has(apt):filtered.some(row=>row[0]===apt)))apt=null;
 local=filtered.filter(r=>(!gu||A[r[0]][0]===gu)&&(apt===null||r[0]===apt));
 ranked=[...by(local,r=>r[0])].sort((a,b)=>b[1].length-a[1].length);
 drawMap();side();$('side').scrollTop=0
}
function mixLabel(){
 const w=D.meta.tabPFN.weight;
 return 'LightGBM '+(100-w)+'% · TabPFN v2 '+w+'%';
}
function mixPrices(light,tab){
 const w=D.meta.tabPFN.weight;
 return '<div class="modelParts"><div><span>LightGBM · '+(100-w)+'%</span><b>'+money(light)+'원</b></div><div><span>TabPFN v2 · '+w+'%</span><b>'+money(tab)+'원</b></div></div>';
}
function decSide(){
 const g=$('gu').value,unit=apt!==null,u=A[apt],r=chosen.get(apt);
 let ids=order.filter(i=>chosen.has(i)&&(!g||A[i][0]===g));
 let title=unit?u[2]:g||'서울 전체';
 let back=(unit||g)?'<button class="back" id="back">'+icon('back')+(unit&&g?g:'서울 전체')+' 보기</button>':'';
 let action=unit?'<button id="fav" aria-label="관심 단지 전환" aria-pressed="'+fav.has(apt)+'" class="fav '+(fav.has(apt)?'saved':'')+'">'+icon('heart')+'</button>':'<span class="pill">'+modeName()+'</span>';
 let meta=unit?esc(u[0]+' '+u[1]+' '+u[3])+(!D.coords[apt]?' · 위치 미확인':''):(currentHorizon()?'예측 가능 단지 ':'추정 가능 단지 ')+num(ids.length)+'곳';
 let html='<section class="block">'+back+'<div class="between"><h1>'+esc(title)+'</h1>'+action+'</div><p class="meta">'+meta+'</p>'+stamp();
 if(unit&&r){
  html+=forecastBox(apt,r,currentHorizon(),'mapstep')+
  '<div class="between"><small>동일 면적·층 구간 실거래 중앙값</small><b>'+money(r[3])+'</b></div><p class="meta">최근 계약 '+date(r[4])+(r[2]<3?' · 비교 거래 부족':'')+(Math.abs(selectedPrice(r,apt)/r[3]-1)>.3?' · 중앙값과 30% 이상 차이':'')+'</p><button class="primary" id="estimate">면적·층별 예측가 보기</button></section>';
  html+=marketPanel(u[0],apt,r[0]);
  let info=D.info[apt];
  if(info&&info[0].includes(u[0])){
   let [road,,b,heat,park]=info;
   html+='<section class="block"><h2>단지 정보</h2><p class="meta">'+esc(road)+'</p><div class="details">'+[['동수',b,'개 동'],['난방',heat,''],['주차',park,'대']].filter(t=>t[1]&&t[1]!=='0').map(([k,v,l])=>'<div><small>'+k+'</small><b>'+esc(v)+l+'</b></div>').join('')+'</div></section>'
  }
  html+='<section class="block"><div class="between"><h2>최근 실거래 내역</h2><button id="history" class="more">전체 보기'+icon('right')+'</button></div><p class="meta">최근 365일 · 면적 필터 적용</p>'+(local.length?liveTable(local.slice(0,8)):'<p class="empty">해당 기간에 거래가 없습니다.</p>')+'</section>'
 }else if(!unit&&ids.length){
  let mid=median(ids.map(i=>values.get(i)));
  const label=trialMode()?'구별 후보 중앙값 · 비교용':currentHorizon()?targetMonth(currentHorizon())+' · 단지별 예측가 중앙값':'단지별 현재 추정가 중앙값';
  html+='<div class="decTotal"><small><b class="dot"></b> '+label+'</small><strong class="hero blue">'+money(mid)+'원</strong>'+outlookSummary(ids,mid,g)+'</div><p class="meta">선택 조건에서 가장 많이 거래된 면적·층 구간을 단지마다 하나씩 비교합니다.</p></section>';
  html+=marketPanel(g||'서울',null,null);
  html+='<section class="block"><div class="between"><h2>거래 많은 단지</h2><button id="viewall" class="more">전체 보기'+icon('right')+'</button></div><p class="meta">최근 365일 전체 거래 건수 순</p><div class="rows">'+ids.slice(0,12).map(unitRow).join('')+'</div></section>'
 }else html+='<p class="empty">선택 조건에 맞는 추정가가 없습니다.</p><button class="primary" id="again">범위 필터 초기화</button></section>';
 $('sideContent').innerHTML=html;
 if($('back'))$('back').onclick=()=>{if(unit){apt=null;render()}else district('')};
 if($('again'))$('again').onclick=()=>{resetRanges();render()};
 if($('districtCompare'))$('districtCompare').onclick=()=>districtCompare(unit?u[0]:g||'서울');
 if($('marketInfo'))$('marketInfo').onclick=()=>marketInfo(unit?u[0]:g||'서울',apt,r?.[0]);
 if($('viewall'))$('viewall').onclick=()=>showUnits(ids,title);
 if(unit)$('fav').onclick=()=>toggleFav(apt);
 if($('estimate'))$('estimate').onclick=()=>calculator(apt);
 if($('history'))$('history').onclick=()=>modal('최근 실거래 '+num(local.length)+'건',liveTable(local))
}
const fullDay=v=>String(v).replace(/^(\d{4})(\d{2})(\d{2})$/,'$1.$2.$3');
const spanLabel=()=>fullDay(D.meta.first)+' – '+fullDay(D.meta.last);
function stamp(){
 const m=D.meta,time=m.updated.slice(0,16).replace('T',' ').replaceAll('-','.');
 const stale=Date.now()-Date.parse(m.updated)>36*3600000;
 return '<button class="sync'+(stale?' stale':'')+'" data-updates="1"><b></b>'+(stale?'갱신 지연 · ':'')+time+' 갱신 · 최신 계약 '+fullDay(m.latest).slice(5)+icon('info')+'</button>'
}
function trainingInfo(m){
 const t=m.training,p=m.tabPFN;
 if(!t)return '<p>LightGBM 학습 '+num(m.trained)+'건 · TabPFN 참조 '+num(p.context)+'건</p>';
 const s=t.serving;
 return '<h3>지도용 모델 학습 범위</h3><p>'+fullDay(s.first)+' – '+fullDay(s.last)+' · '+num(s.days)+'일</p>'+
  '<div class="box"><small>LightGBM 학습 거래</small><strong class="hero blue">'+num(s.trained)+'건</strong>'+
  '<div class="modelParts"><div><span>최근 '+t.recentDays+'일</span><b>'+num(s.recent)+'건</b></div>'+
  '<div><span>이전 '+(s.days-t.recentDays)+'일 · 가중치 '+num(100*t.olderWeight)+'%</span><b>'+num(s.older)+'건</b></div>'+
  '<div><span>TabPFN 참조 거래</span><b>'+num(p.samples)+'건</b></div></div></div>'+
  '<p>같은 단지에 앞선 거래가 있는 지상층 중개거래를 사용합니다. TabPFN은 최근 '+num(p.recentPool)+'건, 최근 1년의 나머지 거래, 그 이전 1년에서 각각 '+num(p.context)+'건을 고릅니다. 세 번의 예측에 각각 '+p.contextWeights.map(w=>num(100*w)+'%').join(' · ')+'의 비중을 둡니다.</p>';
}
function trainingComparison(m){
 if(!m.training)return '';
 const a=m.training.baseline,b=m.training.validation;
 const line=(name,old,current)=>'<div><span>'+name+'</span><b>'+old+' → '+current+'</b></div>';
 return '<h3>학습 범위 확대 전후</h3><p>같은 '+num(m.score[0])+'건을 두 설정으로 검증했습니다. 평균 절대오차율은 낮을수록 좋습니다.</p>'+
  '<div class="box"><small>'+a.days+'일 학습 → '+b.days+'일 학습</small><div class="modelParts">'+
  line('LightGBM 학습',num(a.trained)+'건',num(b.trained)+'건')+line('TabPFN 참조',num(a.tabSamples)+'건',num(b.tabSamples)+'건')+
  [['lightGBM','LightGBM'],['tabPFN','TabPFN'],['blend','혼합 모델']].map(([k,name])=>
   line(name+' 오차율',a.componentMAPE[k].toFixed(4)+'%',m.componentMAPE[k].toFixed(4)+'%')).join('')+'</div></div>';
}
function details(){
 let m=D.meta;
 modal('데이터 갱신 내역','<h3>서울 25개 구 · 매일 오전 7시 17분 수집 예정</h3><p>최근 수집 '+m.updated.slice(0,16).replace('T',' ')+' (한국시간)<br>계약 기간 '+spanLabel()+'<br>가장 최근 계약일 '+fullDay(m.latest)+'</p><div class="box"><small>계약 해제 '+num(m.cancelled)+'건 제외</small><strong class="hero blue">'+num(m.total)+'건</strong><p>추정 '+num(m.estimates)+'곳<br>지도 표시 '+num(m.mapped)+'곳 · 위치 미확인 단지는 검색으로 조회</p></div>'+trainingInfo(m)+'<p>매일 '+num(m.training?.historyDays||820)+'일치를 수집해 최근 365일 거래를 표시합니다. 학습 기간보다 앞선 거래는 비교 사례로 사용합니다. 새 자료의 검증 또는 배포에 실패하면 직전 데이터를 유지합니다. 실제 배포 시각은 달라질 수 있습니다.</p><h3>자치구별 유효 거래</h3><div class="details">'+Object.entries(m.counts).sort().map(([g,n])=>'<div><small>'+esc(g)+'</small><b>'+num(n)+'건</b></div>').join('')+'</div>')
}
function liveTable(rows){
 return '<table><thead><tr><th>계약일</th><th>전용㎡ · 타입</th><th>층</th><th>실거래가</th></tr></thead><tbody>'+rows.map(r=>'<tr><td>'+date(r[1]).slice(2)+(r[6]?'*':'')+'</td>'+typeCell(r[0],r[2])+'<td>'+r[3]+'</td><td>'+money(r[4])+'</td></tr>').join('')+'</tbody></table><p class="meta">* 직거래 · 단위 원</p>'
}
function realSide(){
 const g=$('gu').value,unit=apt!==null,u=A[apt];
 let title=unit?u[2]:g||'서울 전체';
 let back=(unit||g)?'<button class="back" id="back">'+icon('back')+(unit&&g?g:'서울 전체')+' 보기</button>':'';
 let btn=unit?'<button id="fav" aria-label="관심 단지 전환" aria-pressed="'+fav.has(apt)+'" class="fav '+(fav.has(apt)?'saved':'')+'">'+icon('heart')+'</button>':'<span class="pill">실거래가</span>';
 let meta=unit?esc(u[0]+' '+u[1]+' '+u[3])+(!D.coords[apt]?' · 위치 미확인':''):'단지 '+num(ranked.length)+'곳';
 let html='<section class="block">'+back+'<div class="between"><h1>'+esc(title)+'</h1>'+btn+'</div><p class="meta">'+meta+' · 거래 '+num(local.length)+'건</p>'+stamp();
 if(local.length){
  html+='<div class="decTotal"><small><b class="dot green"></b> 실거래가 중앙값</small><strong class="hero">'+money(med(local,4))+'원</strong></div><p class="meta">최근 계약 '+date(local[0][1])+' · '+money(local[0][4])+'원</p>';
 }else html+='<p class="empty">선택 조건에 해당하는 최근 거래가 없습니다.</p>';
 if(unit&&E[apt])html+='<button class="primary" id="estimate">면적·층별 예측가 보기</button>';
 html+='</section>';
 if(local.length){
  let bins=[...by(local,r=>Math.floor(r[1]/100))].slice(0,13).map(([k,v])=>[k,v.length,med(v,4)]);
  let top=Math.max(...bins.map(v=>v[2]));
  html+='<section class="block"><div class="between"><h2>'+(unit?'최근 거래 내역':'거래 많은 단지')+'</h2><button class="more" id="seeAll">전체 보기'+icon('right')+'</button></div>'+(unit?liveTable(local.slice(0,8)):listRows())+'</section>';
  html+='<section class="block"><h2>월별 실거래가 중앙값</h2><p class="meta">거래가 있는 달만 표시 · 최근 신고분은 변동 가능</p>'+bins.map(([m,n,p])=>'<div class="barline"><small>'+ym(m)+'</small><div><b style="width:'+100*p/top+'%"></b></div><strong>'+short(p)+'</strong><small>'+num(n)+'건</small></div>').join('')+'</section>'
 }
 $('sideContent').innerHTML=html;
 if($('back'))$('back').onclick=()=>{if(unit){apt=null;render()}else district('')};
 if(unit)$('fav').onclick=()=>toggleFav(apt);
 if($('estimate'))$('estimate').onclick=()=>calculator(apt);
 if($('seeAll'))$('seeAll').onclick=()=>unit?modal('최근 실거래 '+num(local.length)+'건',liveTable(local)):showUnits(ranked.map(r=>r[0]),title)
}
function periods(){
 let sel=$('period'),mode=model===6?'6-'+currentHorizon():String(model);
 if(sel.dataset.mode===mode)return;
 if(sel.dataset.mode==='4')sel.dataset.savedMonth=sel.value;
 sel.dataset.mode=mode;
 let liveMonths=[...new Set(D.live.map(r=>Math.floor(r[1]/100)))];
 sel.innerHTML=model===6?opt('dec',currentHorizon()?targetMonth(currentHorizon())+' 전망':fullDay(D.meta.last)+' 기준'):model===4?opt('','최근 365일')+liveMonths.map(m=>opt(m,ym(m))).join(''):opt('','2025.11 – 2026.10')+[...months].reverse().map(m=>opt(m,ym(m))).join('');
 if(model===4)sel.value=sel.dataset.savedMonth||'';
 else sel.value=model===6?'dec':'';
 sel.disabled=model===6;
 sel.parentNode.classList.toggle('asof',model===6);
}
function activeRows(){
 return model===5?H:D.live
}
function decStats(){
 let [from,to,n]=D.meta.validation;
 const err=D.meta.componentMAPE;
 const comparison=[['서울 공통 모델',4.2909],['이전 혼합 모델',4.3467],['전세가율 추가',4.3471],['주담대 금리 추가',4.3136],['거래량 추가',4.3566],['주간 지수 추가',4.3228],['네 지표 모두 추가',4.2927]];
 modal('예측 성과',
  '<h2>서울 공통 모델 검증</h2><p>'+mixLabel()+'<br>추가 반영 · '+marketLabel()+'<br>서울 전체 · '+fullDay(from)+' ~ '+fullDay(to)+' · 지상층 중개거래</p>'+
  '<div class="box"><small>평균 절대오차율</small><strong class="hero blue">'+D.meta.mape.toFixed(3)+'%</strong>'+
  '<p>평균 절대오차 '+num(D.score[2])+'만원 · 중앙값 '+num(D.score[1])+'만원<br>평가 '+num(D.score[0])+'건 · LightGBM 학습 '+num(n)+'건</p>'+
  '<div class="modelParts"><div><span>외부 지표 추가 전</span><b>'+err.previous.toFixed(3)+'%</b></div><div><span>LightGBM 단독 오차율</span><b>'+err.lightGBM.toFixed(3)+'%</b></div><div><span>TabPFN v2 단독 오차율</span><b>'+err.tabPFN.toFixed(3)+'%</b></div></div></div>'+
  '<p>수집일 59~30일 전 거래를 따로 떼어 두고, 그보다 앞서 거래된 단지를 평가했습니다. 지도용 모델은 수집일까지의 거래로 다시 학습합니다.</p>'+trainingComparison(D.meta)+
  '<button class="primary" id="districtReport">자치구별 조합 검증 보기</button><h3>학습 확대 전 12개월 연구</h3><p>2025년 11월~2026년 10월 · 동일 거래 48,428건<br>평균 절대오차율은 낮을수록 좋습니다.</p>'+
  '<div class="box">'+comparison.map(([name,value],i)=>'<div style="display:flex;justify-content:space-between;line-height:2" class="'+(i===0?'blue':'')+'"><span>'+name+'</span><b>'+value.toFixed(4)+'%</b></div>').join('')+'</div>'+
  '<p>각 지표는 이전 혼합 모델에 하나씩 추가해 비교했습니다. 서울 공통 모델에는 '+marketLabel()+'를 반영합니다. 과거 자료의 신고 시차를 모두 복원할 수 없어 실제 계약 전 예측 성과와 구분합니다.</p>'+
  '<p><a href="https://github.com/hardids/seoul-apt-lab/blob/main/validation.md" target="_blank" rel="noopener">월별·자치구별 비교 결과 보기 ↗</a></p>'+
  '<button class="primary" id="histStats">기존 연구의 과거 예측 성과 보기</button>');
 $('districtReport').onclick=()=>districtCompare(apt!=null?A[apt][0]:$('gu').value||'서울');
 $('histStats').onclick=()=>{setMode(5);stats()}
}


function guide(){return '<h3>'+fullDay(D.meta.last)+' 추정가</h3><p>최근 '+num(D.meta.training?.serving.days||365)+'일의 지상층 중개거래로 학습한 모델입니다. 같은 단지의 비슷한 면적 거래를 기준으로 지역별 시세 변동과 층 구간을 반영합니다. 서울 공통 모델은 '+marketLabel()+'를 사용합니다. 구별로 계약 전 예측 성과를 확인해 기본 모델을 자동 선택합니다. 매일 두 모델의 예측을 계산한 뒤 '+mixLabel()+'로 합산합니다. <a href="tabpfn-LICENSE.txt" target="_blank" rel="noopener">Built with PriorLabs-TabPFN</a> 예산과 면적 조건을 만족하는 조합 중 거래가 가장 많았던 전용면적과 층 구간을 표시하며, 동률이면 최근 계약을 우선합니다. 신고 시차로 최근 거래는 추후 수정될 수 있습니다.</p>'+trainingInfo(D.meta)+'<h3>단지 세대수</h3><p>단지명 아래의 세대수를 누르면 출처가 열립니다. <a href="https://www.data.go.kr/data/15106861/fileData.do" target="_blank" rel="noopener">한국부동산원 공동주택 단지 식별정보</a>에서 주소·단지명·준공연도를 대조하고 서울시 자료, 건축물대장과 단지별 안내로 보완했습니다. 여러 단지의 합계만 확인한 경우 ‘통합’으로 표시합니다. 동·호별 거주 여부나 매매 건수는 반영하지 않습니다.</p><h3>단지 위치와 상세 정보</h3><p>지도 핀은 <a target="_blank" rel="noopener" href="https://data.seoul.go.kr/dataList/OA-15818/S/1/datasetView.do">서울시 공동주택 아파트 정보</a> 또는 <a target="_blank" rel="noopener" href="https://github.com/gisman/geocoder-kr">geocoder-kr</a>의 단지·지번 대표점입니다. 추가 25곳은 <a href="https://heyzip.kr/" target="_blank" rel="noopener">헤이집</a>에 공개된 해당 지번의 건물 좌표와 대조했습니다. 개별 동의 위치와 다를 수 있습니다. 이름과 주소를 대조한 단지에 한해 서울시 공개 단지 정보를 추가했습니다. 지도의 +숫자는 겹쳐 있는 주변 단지 수입니다.</p>'}


function chart(a){
 let data=by(a,r=>Math.floor(r[1]/100)),pts=months.map(m=>[med(data.get(m)||[],5),med(data.get(m)||[],4)]);
 let vals=pts.flat().filter(n=>n!=null);if(!vals.length)return '<div class="empty">이 조건에 해당하는 거래가 없습니다.</div>';
 let lo=Math.min(...vals),hi=Math.max(...vals),step=Math.max(1000,Math.ceil((hi-lo)/3000)*1000),base=Math.floor(lo/step)*step,top=base+4*step;
 
 let X=i=>40+27.6*i,Y=n=>10+129*(top-n)/(top-base),s='';
 for(let i=0;i<=4;i++){
  let n=base+i*step,y=Y(n);s+='<text x="31" y="'+(y+4)+'" text-anchor="end">'+Number((n/10000).toFixed(1))+'억</text><path d="M40 '+y+'H344" stroke="#e2e9f2" stroke-dasharray="3 3"/>'
 }
 months.forEach((m,i)=>{if([0,2,4,6,8,11].includes(i))s+='<text x="'+X(i)+'" y="160" text-anchor="middle">'+(i===0?'25.11':i===2?'26.1':m%100+'월')+'</text>'});
 for(let k of [1,0]){
  let col=k?'#0aa58d':'#235cf3',path='',circles='',last=false;
  pts.forEach((p,i)=>{if(p[k]==null){last=false;return}
   let x=X(i),y=Y(p[k]);path+=(last?'L':'M')+x+' '+y;last=true;
   circles+='<circle cx="'+x+'" cy="'+y+'" r="'+(i===11?4:2.9)+'" stroke="white" stroke-width="1.2" fill="'+col+'"/>'
  });
  if(k===0&&pts.every(p=>p[0]!=null))s+='<defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="#316bff" stop-opacity=".14"/><stop offset="1" stop-color="#316bff" stop-opacity="0"/></linearGradient></defs><path d="'+path+'L344 139H40Z" fill="url(#fade)"/>';
  s+='<path d="'+path+'" fill="none" stroke="'+col+'" stroke-linejoin="round" stroke-width="2.35"/>'+circles
 }
 return '<div class="graph"><svg viewBox="0 0 356 169" aria-label="월별 거래 중앙값" preserveAspectRatio="none">'+s+pts.map((p,i)=>'<rect data-point="'+i+'" x="'+(X(i)-13.8)+'" y="0" width="27.6" height="169" fill="transparent" data-value="'+ym(months[i])+' · '+(data.get(months[i])||[]).length+'건|AI 예측가 '+money(p[0])+'|실거래가 '+money(p[1])+'"/>').join('')+'</svg><div class="bubble" hidden></div></div>'
}
function pricebox(a){return '<div class="pricebox"><div><small><b class="dot"></b>AI 예측가 중앙값</small><strong class="blue">'+money(med(a,5))+'</strong></div><div><small><b class="dot green"></b>실거래가 중앙값</small><strong>'+money(med(a,4))+'</strong></div></div>'}
function listRows(start=0,limit=5){return ranked.slice(start,start+limit).map(([id,a],i)=>'<button class="row" data-unit="'+id+'"><span class="rank">'+(i+start+1)+'</span><span class="name">'+esc(A[id][2])+'<small>'+esc(A[id][0]+' '+A[id][1])+' · '+complexFacts(id)+' · '+num(a.length)+'건</small>'+subwayRow(id)+'</span><span class="tail">'+short(med(a,model))+'<small>'+(model===5?'예측':'실거래')+' 중앙값</small></span>'+icon('right')+'</button>').join('')}
function tx(a){return '<table><thead><tr><th>계약일</th><th>전용㎡ · 타입</th><th>층</th><th>예측가</th><th>실거래가</th></tr></thead><tbody>'+a.map(r=>'<tr><td>'+date(r[1]).slice(2)+(r[6]?'*':'')+'</td>'+typeCell(r[0],r[2])+'<td>'+r[3]+'</td><td class="blue">'+short(r[5])+'</td><td>'+short(r[4])+'</td></tr>').join('')+'</tbody></table><p class="meta">* 표시된 계약은 직거래 · 가격은 0.1억 단위 반올림</p>'}
function side(){
 renderSide();
 const summary=rangeSummary();
 if(apt===null&&summary){
  $('side').querySelector('.block p.meta').insertAdjacentHTML('afterend',
   '<p class="meta filterScope">'+esc(summary)+(rangeFilters.households?' · 통합·미확인 단지 제외':'')+'</p>');
 }
 if(apt!==null){
  const head=$('side').querySelector('.block');
  head.querySelector('p.meta').insertAdjacentHTML('afterend',householdFacts(apt)+subwayFacts(apt,true));
  const station=head.querySelector('#showStation');
  if(station)station.onclick=()=>focusStation(apt);
  const entry=head.querySelector('#estimate');
  if(entry)entry.insertAdjacentHTML('beforebegin',unitButton(apt));
  else head.insertAdjacentHTML('beforeend',unitButton(apt));
  if(model!==5&&!currentHorizon())head.insertAdjacentHTML('afterend',accuracyPanel())
 }
}
function renderSide(){
 if(model===6){decSide();return}
 if(model===4){realSide();return}

 let g=$('gu').value,unit=apt!==null,u=A[apt],title=unit?u[2]:g||'서울 전체',act=unit||g;
 let back=act?'<button class="back" id="back">'+icon('back')+(unit&&g?g:'서울 전체')+' 보기</button>':'';
 let extra=unit?'<button id="fav" aria-label="관심 단지 전환" aria-pressed="'+fav.has(apt)+'" class="fav '+(fav.has(apt)?'saved':'')+'">'+icon('heart')+'</button>':'<span class="pill">'+(g?'서울특별시':new Set(local.map(r=>A[r[0]][0])).size+'개 자치구')+'</span>';
 let meta=(unit?esc(u[0]+' '+u[1]+' '+u[3]):'단지 '+num(ranked.length)+'곳')+' · 거래 '+num(local.length)+'건';
 let scope=$('period').value?H.filter(r=>(!g||A[r[0]][0]===g)&&(!unit||r[0]===apt)&&matchesTransaction(r)):local;
 $('sideContent').innerHTML='<section class="block">'+back+'<div class="between"><h1>'+esc(title)+'</h1>'+extra+'</div><p class="meta">'+meta+'</p>'+
 (local.length?pricebox(local):'<p class="empty">선택한 조건에 맞는 거래가 없습니다.</p><button class="more" id="again">필터 초기화</button>')+
 (unit?'<button id="estimate" class="primary" '+(E[apt]?'':'disabled')+'>'+(E[apt]?'최신 가격 예측':'추정 자료 부족')+'</button>':'')+'</section>'+
 '<section class="block"><div class="between"><h2>월별 가격 추이</h2>'+dots+'</div>'+chart(scope)+($('period').value?'<p class="meta">추이 그래프는 전체 12개월 기준입니다.</p>':'')+'</section>'+
 (local.length?'<section class="block"><div class="between"><h2>'+(unit?'최근 거래 내역':'거래 많은 단지')+'</h2><button id="all" class="more">전체 보기'+icon('right')+'</button></div>'+(unit?tx(local.slice(0,8)):'<div class="rows">'+listRows()+'</div>')+'</section>':'');
 if($('back'))$('back').onclick=()=>{if(unit){apt=null;render()}else district('')};
 if($('again'))$('again').onclick=reset;
 if(unit){$('fav').onclick=()=>toggleFav(apt);$('estimate').onclick=()=>calculator(apt)}
 if($('all'))$('all').onclick=()=>{if(unit)modal('전체 거래 '+num(local.length)+'건',tx(local));else {modal('거래 많은 단지 '+num(ranked.length)+'곳','<div id="fullList">'+listRows(0,60)+'</div><button class="primary" id="moreRows">더 보기</button>');let ix=60;$('moreRows').hidden=ix>=ranked.length;$('moreRows').onclick=()=>{$('fullList').insertAdjacentHTML('beforeend',listRows(ix,60));ix+=60;$('moreRows').hidden=ix>=ranked.length}}};
 let graph=document.querySelector('.graph');if(graph){let b=graph.querySelector('.bubble');graph.onpointermove=graph.onclick=e=>{let p=e.target.dataset.value;b.hidden=!p;if(!p)return;b.innerHTML=p.replaceAll('|','<br>');b.style[+e.target.dataset.point>5?'left':'right']='2%';b.style[+e.target.dataset.point>5?'right':'left']='auto'};graph.onpointerleave=()=>b.hidden=true}
}
const bands=['1~3층','4~9층','10~15층','16층 이상'];
function calculator(id,requestedArea){
 if(id==null||!E[id]){
  modal('AI 가격 예측','<p>현재 추정가와 시점별 예측가를 확인할 단지를 선택하세요.</p><br><input id="findCalc" class="field" placeholder="단지명 또는 지역 검색" aria-label="예측할 단지 검색"><div class="searchlist" id="choices"></div><p>최근 365일 중개거래가 있는 '+num(Object.keys(E).length)+'개 단지를 대상으로 합니다.</p>');
  $('findCalc').oninput=()=>{$('choices').innerHTML=match($('findCalc').value,true).slice(0,100).map(id=>item(id,'calc')).join('')||'<div class="empty">추정 가능한 단지가 없습니다.</div>'};
  $('findCalc').oninput();$('findCalc').focus();return
 }
 let u=A[id],units=E[id],areas=[...new Set(units.map(r=>r[0]))];
 modal('AI 가격 예측','<button class="back" id="change">'+icon('back')+'다른 단지 선택</button><h2>'+esc(u[2])+'</h2><p>'+esc(u[0]+' '+u[1]+' '+u[3])+'</p>'+householdFacts(id)+subwayFacts(id)+'<div class="choice"><label>전용면적 · 타입<select id="size">'+areas.map(a=>opt(a,unitText(id,a,true))).join('')+'</select></label><label>층 구간<select id="band"></select></label></div><div id="utCalcInfo"></div><div id="result"></div><p>현재 추정가에 반영한 지표 · '+marketLabel(u[0])+'<br>LightGBM은 최근 '+num(D.meta.training?.serving.days||365)+'일의 지상층 중개거래 '+num(D.count)+'건을 학습했습니다. TabPFN v2는 이 중 '+num(D.meta.tabPFN.samples||D.meta.tabPFN.context)+'건을 참조합니다. 신고 지연 또는 해제에 따라 값이 바뀔 수 있습니다.</p><h3>현재 추정가의 서울 공통 모델 검증</h3><p>'+fullDay(D.meta.validation[0])+'~'+fullDay(D.meta.validation[1])+' 중개거래 중 학습 이력이 있는 단지의 '+num(D.score[0])+'건을 검증했습니다. 절대오차 중앙값은 '+num(D.score[1])+'만원입니다. 개별 주택의 향·조망·수리 상태는 반영하지 않습니다.</p><button class="primary" data-history="'+id+'">이 단지 거래 내역 보기</button>');
 $('change').onclick=()=>calculator();
 let best=units.find(u=>u[0]===requestedArea)||(model===6&&chosen.get(id))||units.slice().sort((a,b)=>b[2]-a[2])[0];$('size').value=best[0];
 let calcMonths=currentHorizon();
 let result=()=>{
  const row=units.find(r=>r[0]===+$('size').value&&r[1]===+$('band').value);
  const [a,,n,m,last]=row,p=trialMode()?row[9]:projectedPrice(id,row[5],calcMonths);
  const ratio=leasePercent(id,a);
  $('result').innerHTML=forecastBox(id,row,calcMonths,'calcstep')+
   '<div class="leaseLine">전세가율 · '+Math.floor(a)+'㎡대 <b>'+(ratio==null?'자료 부족':ratio.toFixed(1)+'%')+'</b></div><p>같은 면적·층 구간 중개거래 '+n+'건'+(n<3?' · 비교 거래 부족':'')+'<br>실거래 중앙값 '+money(m)+'원 · 최근 계약 '+date(last)+'</p>'+(Math.abs(p/m-1)>.30?'<p class="warn">비교 거래 중앙값과 30% 이상 차이가 납니다. 개별 거래를 확인하세요.</p>':'');
 };
 $('result').onclick=e=>{
  const step=e.target.closest('button[data-calcstep]');
  if(!step)return;
  calcMonths=+step.dataset.calcstep;result();
  $('result').querySelector('[aria-pressed="true"]').focus({preventScroll:true});
 };
 $('size').onchange=()=>{
  $('utCalcInfo').innerHTML=calculatorType(id,+$('size').value);
  $('band').innerHTML=units.filter(r=>r[0]===+$('size').value).map(r=>opt(r[1],bands[r[1]])).join('');result()};
 $('band').onchange=result;$('size').onchange();$('band').value=best[1];result()
}
function stats(){
 if(model!==5){decStats();return}
 let a=local,err=r=>Math.abs(r[4]-r[5]),mae=arr=>num(arr.reduce((s,r)=>s+err(r),0)/arr.length),hit=a.filter(r=>err(r)<=r[4]*.1).length;
 if(!a.length){modal('예측 성과','<p>필터 조건에 맞는 거래가 없습니다.</p>');return}
 let groups=by(a,r=>Math.floor(r[1]/100));
 modal('예측 성과','<h2>'+esc(apt!==null?A[apt][2]:$('gu').value||'서울 전체')+'</h2><p>선택 조건에서 과거 거래 '+num(a.length)+'건을 비교했습니다.</p><div class="box"><small>절대오차 중앙값</small><strong class="hero blue">'+num(median(a.map(err)))+'만원</strong><p>평균 절대오차 '+mae(a)+'만원 · 실거래가 ±10% 이내 '+(100*hit/a.length).toFixed(1)+'%</p></div><p>TabPFN Fast 회귀모형이 예측한 가격과 실거래가 차이의 절댓값입니다. 최신 추정 결과는 AI 가격 예측에서 볼 수 있습니다.</p><table><thead><tr><th>계약월</th><th>거래 수</th><th>오차 중앙값</th><th>평균 절대오차</th></tr></thead><tbody>'+months.filter(m=>groups.has(m)).map(m=>{let g=groups.get(m);return '<tr><td>'+ym(m)+'</td><td>'+num(g.length)+'</td><td>'+num(median(g.map(err)))+'만</td><td>'+mae(g)+'만</td></tr>'}).join('')+'</tbody></table>')
}
function info(){
 modal('자료 안내',outlookHelp()+typeHelp()+'<h3>가까운 지하철역과 역세권</h3><div class="hhSource">'+subwayGuide()+'</div>'+guide()+ '<h3>과거 예측 연구 자료</h3><p><a target="_blank" rel="noopener" href="https://land.seoul.go.kr/land/rtms/transactionInfo.do">서울부동산정보광장</a>의 서울 아파트 매매 자료를 활용했습니다. 2025년 11월~2026년 10월 계약 중 해제 표시를 제외한 65,383건입니다. 중개거래와 직거래를 포함합니다. 단지는 법정동·지번·건물명·건축연도로 구분합니다.</p><h3>지도 읽는 법</h3><p>실거래가는 최근 365일, 과거 예측은 기존 연구 기간에 해당합니다. 두 화면의 숫자는 선택한 기간과 조건에 맞는 거래별 가격의 중앙값입니다. 구를 누르면 단지 지도로 확대됩니다. 예산은 화면에 선택한 시점의 가격에 적용됩니다. 면적은 전용면적입니다. 필터의 막대는 다른 조건을 충족한 구간별 단지 수입니다. 같은 단지가 여러 구간에 포함될 수 있습니다. 연차는 자료 기준 연도에서 준공연도를 뺀 값입니다. 세대수 조건을 걸면 개별 세대수를 확인할 수 없는 단지는 제외됩니다. 월별 그래프에는 거래 구성 변화도 반영됩니다.</p><h3>예측값의 기준</h3><p>과거 예측가는 기존 연구의 TabPFN Fast 회귀 결과입니다. 매달 직전 12개월로 다음 달 거래를 사후 검증했습니다. 법정동·전용면적·층·건축연도·계약월을 사용했으며, 당시 신고 시점까지는 복원하지 못했습니다. 최신 가격은 별도 실험 모델로 추정합니다. 실제 매물이나 거래 보장 가격을 의미하지 않습니다.</p><h3>저장과 출처</h3><p>관심 단지는 현재 브라우저에 저장됩니다. 매일 오전 7시 17분(한국시간) 수집을 시작합니다. 수집 또는 배포가 지연되면 직전 자료를 표시합니다. 자치구 경계는 <a href="https://github.com/southkorea/seoul-maps" target="_blank" rel="noopener">southkorea/seoul-maps</a>의 2015년 JUSO 자료를 단순화해 사용했습니다. 글꼴은 Pretendard입니다.</p>')
}
function reset(){clearFilters();districtMode=false;horizon=0;model=4;render();overview()}
async function unpack(resp){
 if(!resp.ok)throw Error('데이터 로딩 실패');
 return new Response(resp.body.pipeThrough(new DecompressionStream('gzip'))).json()
}
async function previewSales(link){
 const data=await unpack(await fetch(link.href,{priority:'high'}));
 if(data.release===link.dataset.release)showEarlyLayer(data)
}
async function init(){
 const link=$('mapStart');
 bootMap();
 const preview=link&&previewSales(link).catch(()=>{}); // Optional, including on older static previews.
 try{
  const resp=link?await fetch('prices.bin?v='+link.dataset.release,{priority:'low'}):await fetch('prices.bin?v=19',{cache:'no-cache'});
  D=await unpack(resp);
 }catch(err){await preview;throw err}
 A=D.apts;H=D.hist;E=D.est;histGroups=by(H,r=>r[0]);liveGroups=by(D.live,r=>r[0]);groups=liveGroups;
 order=A.map((_,id)=>id).sort((a,b)=>(liveGroups.get(b)?.length||0)-(liveGroups.get(a)?.length||0));
 try{
  const saved=safeStored('aptFavKeys');
  if(saved){
   const keys=new Set(JSON.parse(saved));
   fav=new Set(order.filter(i=>keys.has(JSON.stringify(A[i]))));
  }
 }catch{fav=new Set()}
 terms=A.map((a,id)=>[a.join(' '),a[0]+a[2],...apartmentAliases(D.unitTypes,id).flatMap(n=>
   [n,a[0]+n,a[1]+n,a[0]+a[1]+n])].map(norm).join(' '));
 $('gu').innerHTML=opt('','서울 전체')+gus.map(x=>opt(x,x)).join('');
 periods();
 $('likesN').textContent=fav.size||'';
 $('gu').onchange=()=>district($('gu').value);
 $('period').onchange=refreshScope;
 initRangeFilters();initOutlook();
 $('query').oninput=$('query').onfocus=query;
 $('query').onkeydown=e=>{if(e.isComposing)return;if(e.key==='Escape')clearSearch();if(e.key==='Enter')$('matches').querySelector('button')?.click()};
 $('clear').onclick=clearSearch;$('reset').onclick=$('brand').onclick=$('home').onclick=reset;
 $('stats').onclick=()=>model===5?stats():auditView();$('calc').onclick=()=>calculator(apt);$('info').onclick=info;
 $('types').onclick=()=>apt==null?typeDirectory($('gu').value):typeDetail(apt);
 $('likes').onclick=()=>modal('관심 단지',[...fav].filter(i=>A[i]).map(i=>item(i)).join('')||'<p class="empty">단지 상세 화면에서 하트를 누르면 여기에 저장됩니다.</p>');
 $('close').onclick=()=>$('overlay').close();
 document.addEventListener('click',e=>{
  let b=e.target.closest('button,[data-gu]');
  if(!e.target.closest('#finder'))$('matches').hidden=true;
  if(e.target===$('overlay')&&!e.target.closest('.dh,#content')){let r=$('overlay').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('overlay').close()}
  if(!b)return;let d=b.dataset;
  if(d.mode){setMode(+d.mode)}
  if(d.mapstep!=null){
   setMode(6,+d.mapstep);
   $('side').querySelector('[data-mapstep][aria-pressed="true"]')?.focus({preventScroll:true});
  }
  if(d.audit)auditView();
  if(d.unitTypes!=null)typeDetail(+d.unitTypes);
  if(d.unitPrice!=null)calculator(+d.unitPrice,+d.sqm);
  if(d.gu)district(d.gu);
  if(d.place!=null)openApt(+d.place);if(d.open!=null)openApt(+d.open,true);
  if(d.unit!=null)openApt(+d.unit);
  if(d.updates)details();if(d.history!=null){clearFilters(+d.history);model=4;openApt(+d.history,true)}if(d.calc!=null)calculator(+d.calc)
 });
 finishMap()
}
init().catch(err=>{
 console.error(err);
 const partial=!!(map&&earlyLayer&&mapStarting);
 if(!partial)document.body.classList.add('mapPending');
 if(partial)$('mapProgress').innerHTML='상세 자료 연결 실패 · <a href="">다시 시도</a>';
 $('sideContent').innerHTML='<section class="block"><h1>'+(partial?'실거래가 요약만 표시합니다':'지도를 불러오지 못했습니다')+'</h1>'+
  '<p class="meta">연결을 확인하고 최신 브라우저에서 다시 시도해 주세요. 아래 요약과 구별 분석은 계속 이용할 수 있습니다.</p>'+
  '<a class="plainLink" href="./">지도 다시 열기</a> · <a class="plainLink" href="report.html">구별 실거래 분석 읽기</a></section>'
});
