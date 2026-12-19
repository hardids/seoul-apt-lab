'use strict';
// Published forecasts only. The independent holdout and the research archive stay separate.
const rate = (n, total) => (100*n/total).toFixed(1)+'%';
function accuracyPanel(){
 const a=D.audit.apartments[apt]||{n:0,eligible:0};
 const label=a.n?num(a.n)+'건 비교':'비교 대기';
 const body=a.n?'<div class="auditMetrics"><div><small>±5% 이내</small><strong class="blue">'+rate(a.within5,a.n)+'</strong></div><div><small>평균 절대오차율</small><strong>'+a.mape.toFixed(1)+'%</strong></div></div>':
 '<p class="meta">'+(a.eligible?'신고된 거래와 조건이 일치하는 사전 예측값이 없습니다.':'계약 전 예측값과 비교할 거래가 신고되면 표시됩니다.')+'</p>';
 return '<section class="block auditPanel"><div class="between"><h2>계약 전 추정가 정확도</h2><span class="pill">'+label+'</span></div>'+body+'<button class="more" data-audit="yes">계약 전 예측 비교'+icon('right')+'</button></section>';
}
function auditSummary(rows){
 if(!rows.length)return '';
 let e=0,pct=0,five=0,ten=0;
 for(const [idx,day,p] of rows){
  const actual=D.live[idx][4],gap=Math.abs(actual-p),f=gap/actual;
  e+=gap;pct+=f;five+=f<=.05;ten+=f<=.1;
 }
 const n=rows.length;
 return '<div class="box"><small>실거래가 ±5% 이내</small><strong class="hero blue">'+rate(five,n)+'</strong><p>'+num(n)+'건 중 '+num(five)+'건 · ±10% 이내 '+rate(ten,n)+'</p></div>'+
 '<div class="auditMetrics"><div><small>평균 절대오차율</small><strong>'+rate(pct,n)+'</strong></div><div><small>평균 절대오차</small><strong>'+num(e/n)+'만원</strong></div></div>'+
 (n<5?'<p class="meta">비교 건수가 5건 미만이므로 해석에 주의하세요.</p>':'');
}
function auditView(id=apt,kind='all',page=0){
 const gu=$('gu').value, report=D.audit, s=report.summary;
 const belongs=i=>id!==null?i===id:!gu||A[i][0]===gu;
 const scope=id!==null?A[id][2]:(gu||'서울 전체');
 const included=r=>belongs(r[0])&&(kind==='all'||r[6]===Number(kind));
 const rows=report.matches.filter(([idx])=>included(D.live[idx]));
 const pool=D.live.filter(r=>included(r)&&20000000+r[1]>s.first);
 const n=rows.length;
 let html='<div class="between"><h2>'+esc(scope)+'</h2><span class="pill">'+num(n)+'건 비교</span></div>'+
 '<p class="meta">최근 365일 · 전체 면적·가격 기준 · '+fullDay(s.first)+'부터 예측 보관</p>'+
 '<div class="auditTabs">'+[['all','전체'],['0','중개거래'],['1','직거래']].map(([k,t])=>'<button data-kind="'+k+'" aria-pressed="'+(kind===k)+'">'+t+'</button>').join('')+'</div>';
 html+=n?auditSummary(rows):'<div class="box"><h3>비교할 거래를 기다리고 있습니다</h3><p>'+(pool.length?'같은 단지·전용면적·층 구간의 계약 전 예측값이 없습니다.':'첫 예측 보관일 다음 날부터 체결된 거래가 신고되면 자동으로 비교합니다.')+'</p></div>';
 html+='<p class="meta">보관 시작일 이후 계약 '+num(pool.length)+'건 중 '+num(n)+'건 비교 · 조건 불일치 또는 예측 없음 '+num(pool.length-n)+'건</p>';
 const limit=15;
 if(n&&id===null){
  const grouped=[...by(rows,([idx])=>D.live[idx][0])].sort((a,b)=>b[1].length-a[1].length);
  html+='<h3>단지별 결과</h3><p>비교 건수가 많은 순 · 오른쪽은 ±5% 이내 비율</p>';
  html+=grouped.slice(page*limit,(page+1)*limit).map(([i,group])=>{
   const hits=group.filter(([idx,day,p])=>Math.abs(D.live[idx][4]-p)<=.05*D.live[idx][4]).length;
   return '<button class="row" data-auditid="'+i+'"><span class="name">'+esc(A[i][2])+'<small>'+esc(A[i][0]+' '+A[i][1])+' · '+num(group.length)+'건</small></span><b class="blue">'+rate(hits,group.length)+'</b>'+icon('right')+'</button>'
  }).join('');
  html+=auditPages(page,grouped.length,limit)
 }else if(n){
  html+='<h3>거래별 비교</h3>';
  html+=rows.slice(page*limit,(page+1)*limit).map(([idx,day,p])=>{
   const [homeId,d,area,f,actual,,direct]=D.live[idx],diff=p-actual;
   return '<div class="auditTrade"><div class="between"><b>'+esc(unitText(homeId,area,true))+' · '+f+'층 · '+(direct?'직거래':'중개거래')+'</b><strong class="blue">'+(diff>0?'+':'')+(diff/actual*100).toFixed(1)+'%</strong></div><div class="between"><small>'+fullDay(day)+' 예측</small><b>'+money(p)+'원</b></div><div class="between"><small>'+date(d)+' 계약</small><b>'+money(actual)+'원</b></div></div>'
  }).join('');
  html+=auditPages(page,n,limit)
 }
 html+=outlookNote(id!==null?A[id][0]:gu)+'<h3>계약 전 추정가 비교 기준</h3><p>한국시간 계약일 0시 직전에 마지막으로 공개한 예측표를 사용합니다. 같은 단지·전용면적·층 구간의 가격이 있어야 비교합니다. 당일 예측과 해제된 거래는 제외합니다. 거래별 오차율은 예측가에서 실거래가를 뺀 값을 실거래가로 나눈 비율입니다.</p>';
 if(id!==null)html+='<button class="primary" id="auditOpen">단지 상세 보기</button>';
 html+='<button class="more auditLink" id="holdout">별도 모델 검증 결과 보기'+icon('right')+'</button>';
 modal('예측 성과','<p>계약 전에 공개한 당시 시세 추정가와 실거래가를 비교합니다. 미래 예측은 아래의 ‘예측 방법과 지수 오차’에서 확인하세요.</p>'+html);
 const c=$('content');
 c.querySelectorAll('[data-kind]').forEach(b=>b.onclick=()=>auditView(id,b.dataset.kind));
 c.querySelectorAll('[data-auditid]').forEach(b=>b.onclick=()=>auditView(+b.dataset.auditid,kind));
 c.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>auditView(id,kind,+b.dataset.page));
 if($('auditOpen'))$('auditOpen').onclick=()=>{if(apt===id)$('overlay').close();else openApt(id,true)};
 $('holdout').onclick=decStats
}
function auditPages(page,count,limit){
 if(count<=limit)return '';
 return '<div class="between pager"><button data-page="'+(page-1)+'" '+(!page?'disabled':'')+'>이전</button><small>'+(page+1)+' / '+Math.ceil(count/limit)+'</small><button data-page="'+(page+1)+'" '+((page+1)*limit>=count?'disabled':'')+'>다음</button></div>'
}

