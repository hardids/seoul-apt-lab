'use strict';
const marketNames={J:'전세가율',R:'주택담보대출금리',V:'거래량',W:'주간 매매지수'};
function marketLabel(gu){
 const s=D.meta.market.plan[gu];
 if(s)return groupLabel(trialMode()?s.best:s.active);
 if(gu==='서울'&&trialMode())return '자치구별 비교 조합';
 if(gu==='서울'&&D.meta.market.selection.candidates.length)return '자치구별 자동 선택';
 return groupLabel(D.meta.market.active);
}
function leasePercent(id,area){
 if(id==null || area==null)return null;
 return D.jeonse[id]?.[Math.floor(area)]??null;
}
function marketRatio(gu,id,area){
 if(id!=null)return leasePercent(id,area);
 const ratios=Object.entries(D.jeonse).filter(([key])=>gu==='서울'||A[key][0]===gu)
   .flatMap(([,values])=>Object.values(values));
 return ratios.length?median(ratios):null;
}
function marketPanel(gu,id,area){
 const m=D.meta.market, d=m.districts[gu], ratio=marketRatio(gu,id,area);
 const tile=(key,value,period)=>'<div><dt>'+marketNames[key]+'</dt><dd>'+value+'</dd><small>'+period+'</small></div>';
 const label=id==null?'면적별 비율 중앙값':Math.floor(area)+'㎡대 · 해당 단지';
 const change=(d.weekPct>0?'+':'')+d.weekPct.toFixed(2)+'%';
 return '<section class="block marketPanel"><div class="between"><h2>'+esc(gu)+' 시장 지표</h2>'+
  '<button class="more" id="marketInfo">기준과 출처'+icon('right')+'</button></div><dl class="marketGrid">'+
  tile('R',m.rate.toFixed(2)+'%',Math.floor(m.rateMonth/100)+'.'+String(m.rateMonth).slice(4)+' · 전국')+
  tile('W',d.index.toFixed(2),fullDay(m.week).slice(5)+' · 전주 대비 '+change)+
  tile('J',ratio==null?'자료 부족':ratio.toFixed(1)+'%',label)+
  tile('V',num(d.volume)+'건',fullDay(m.volumeFirst).slice(5)+' ~ '+fullDay(m.volumeLast).slice(5))+
  '</dl><p class="marketActive">'+(trialMode()?'구별 후보에 반영한 지표':'기본 추정가에 반영한 지표')+'</p><p class="marketTags">'+marketLabel(gu)+'</p>'+districtIntro(gu)+'</section>';
}
function marketInfo(gu,id,area){
 const m=D.meta.market, d=m.districts[gu];
 const rule=m.plan[gu],used=k=>!rule&&(trialMode()||m.selection.candidates.length)?'구별 적용 상이':(rule?(trialMode()?rule.best:rule.active):m.active).includes(k)?'예측 반영':'참고용';
 const link=(url,label)=>'<a target="_blank" rel="noopener" href="'+url+'">'+label+' ↗</a>';
 const ratio=marketRatio(gu,id,area);
 modal('시장 지표 기준과 출처',
  '<h2>'+esc(gu)+' · '+fullDay(D.meta.last)+' 기준</h2>'+
  '<p>전국 금리와 지역별 시장 지표를 매일 확인합니다. 공표일과 계약일이 달라 지표마다 기준 기간이 다릅니다.</p>'+
  '<h3>주택담보대출금리 · '+used('R')+'</h3><p>'+Math.floor(m.rateMonth/100)+'년 '+(m.rateMonth%100)+'월 전국 예금은행 신규 취급액 기준 연 '+m.rate.toFixed(2)+'%입니다. 금리 수준과 1개월·3개월 전 대비 변화를 계산합니다.<br>'+
  link('https://www.bok.or.kr/portal/bbs/B0000501/view.do?menuNo=200690&nttId='+m.rateId,'한국은행')+' · '+fullDay(m.ratePublished)+' 발표</p>'+
  '<h3>주간 매매지수 · '+used('W')+'</h3><p>'+fullDay(m.week)+' 아파트 매매가격지수 '+d.index.toFixed(2)+' · 4주 변동률 '+(d.fourWeekPct>0?'+':'')+d.fourWeekPct.toFixed(2)+'%입니다. 자치구의 1·4·12주와 서울 전체의 4주 변동률을 계산합니다.<br>'+
  link('https://www.reb.or.kr/r-one/portal/bbs/rpt/selectBulletinPage.do?bbsCd=RPT&seq=3140','한국부동산원')+' · '+fullDay(m.weekPublished)+' 발표</p>'+
  '<h3>전세가율 · '+used('J')+'</h3><p>'+(ratio==null?'일치하는 거래가 부족합니다.':(id==null?'이 지역의 단지·면적별 비율 중앙값은 ':Math.floor(area)+'㎡대 이 단지의 전세가율은 ')+ratio.toFixed(1)+'%입니다.')+
  ' 같은 단지에서 전용면적의 정수 부분이 같은 거래를 모아 ㎡당 전세 보증금 중앙값을 ㎡당 매매가 중앙값으로 나눕니다. 월세와 단지를 구분할 수 없는 사례는 제외합니다. 전세 자료의 준공연도 표기는 조회 기간에 따라 달라질 수 있습니다.<br>'+
  link('https://land.seoul.go.kr/land/rent/rentApartment.do','서울시 전세 실거래')+' · '+fullDay(m.jeonseFirst)+' ~ '+fullDay(m.volumeLast)+'</p>'+
  '<h3>거래량 · '+used('V')+'</h3><p>해제된 거래를 제외한 지상층 중개 매매 '+num(d.volume)+'건입니다. 최근 30일은 신고 지연을 고려해 전세가율과 거래량 집계에서 제외합니다. 지도 필터와 별도로 지역 전체를 집계합니다.<br>'+
  link('https://land.seoul.go.kr/land/rtms/transactionInfo.do','서울시 매매 실거래')+' · '+fullDay(m.volumeFirst)+' ~ '+fullDay(m.volumeLast)+'</p>');
}

let districtMode=false;
function groupLabel(code,compact=false){
 const labels=compact?{J:'전세가율',R:'금리',V:'거래량',W:'주간 지수'}:marketNames;
 return [...code].map(k=>labels[k]).join(' · ')||'외부 지표 없음';
}
function trialMode(){return model===6&&districtMode}
function selectedPrice(row,id){return trialMode()?row[9]:projectedPrice(id,row[5],currentHorizon())}
function trialPrices(gu,base,candidate){
 const s=D.meta.market.plan[gu];
 const price=(name,value,highlight)=>'<div class="guPrice'+(highlight?' guFocus':'')+'"><span>'+name+'</span><b>'+money(value)+'원</b></div>';
 return '<div class="guPair">'+price('서울 공통',base,!trialMode()&&s.active===D.meta.market.active)+
   price('구별 후보',candidate,trialMode()||s.active!==D.meta.market.active)+
   '<small>지도 기본 · '+defaultName(s)+'<br>'+gu+' 후보 · '+groupLabel(s.best,true)+'</small></div>';
}
function overallTrial(key){
 const entries=Object.values(D.meta.market.plan).map(r=>r[key]);
 const n=entries.reduce((sum,r)=>sum+r[0],0);
 return [n,...[1,2].map(i=>entries.reduce((sum,r)=>sum+r[0]*r[i],0)/n)];
}
function defaultName(rule){
 return rule.active===D.meta.market.active?'서울 공통':'구별 후보';
}
function defaultReason(rule){
 const d=rule.decision;
 if(d.reason==='collecting')return '거래 누적 중';
 if(d.reason==='identical')return '두 조합 동일';
 if(d.reason==='uncertain')return '차이 불확실 · 유지';
 return d.reason==='candidate'?'구별 후보 우세':'서울 공통 우세';
}
function districtIntro(gu){
 const m=D.meta.market, p=m.selection, s=m.plan[gu], n=p.candidates.length;
 const subtitle=s?'지도 기본 · '+defaultName(s)+' · '+defaultReason(s):'구별 계약 전 예측을 매일 비교합니다.';
 return '<div class="guPanel"><div class="between"><h2>'+esc(gu)+' 자동 모델 선택</h2><button class="more" id="districtCompare">검증 결과'+icon('right')+'</button></div>'+
   '<p>'+subtitle+'</p>'+(s?coverage(s.decision,p):'<div class="guScore"><div>서울 공통 적용<b>'+(gus.length-n)+'개 구</b></div><div>구별 후보 적용<b>'+n+'개 구</b></div></div>')+
   '<p>'+fullDay(p.asof)+' 기준 · 계약 후 '+p.lag+'일 경과분</p></div>';
}
function coverage(d,p){
 const entries=[['거래',d.n,p.minTrades,'건'],['단지',d.complexes,p.minComplexes,'곳'],['거래 주',d.weeks,p.minWeeks,'주']];
 return '<div class="autoCounts">'+entries.map(([label,n,min,u])=>'<div><small>'+label+'</small><b>'+num(n)+u+'</b><span>기준 '+min+u+'</span><progress aria-label="'+label+' 충족도" max="'+min+'" value="'+Math.min(min,n)+'"></progress></div>').join('')+'</div>';
}
function autoReport(gu){
 const m=D.meta.market,p=m.selection,s=m.plan[gu];
 const rules='<details class="autoRules"><summary>자동 전환 기준</summary><p>현재 학습 방식으로 계산한 예측 중 같은 단지·면적·층 구간의 계약일 직전 두 가격을 비교합니다. 최근 '+p.days+'일 중 계약 후 '+p.lag+'일 이상 지난 지상층 중개거래만 사용합니다. 해제된 거래는 제외합니다.</p>'+
   '<p>구별 '+p.minTrades+'건, '+p.minComplexes+'개 단지, 거래가 있는 '+p.minWeeks+'주 이상이면 계약 주 단위로 '+num(p.draws)+'회 재표본 추출합니다. 두 모델의 평균 절대오차율 차이에서 가운데 '+p.confidence+'% 범위가 0을 벗어나면 오차가 낮은 쪽을 기본으로 씁니다. 우열이 불분명하면 현재 모델을 유지하고, 표본이 부족하면 서울 공통 모델을 씁니다.</p></details>';
 const period='<p class="autoPeriod">계약일 '+fullDay(p.start)+' ~ '+fullDay(p.end)+'<br>'+fullDay(p.asof)+' 집계 · 실제 공개 가격 기준</p>';
 if(!s){
   const n=p.candidates.length;
   return '<section class="autoReport"><h2>서울 25개 구 · 자동 선택</h2><div class="guScore"><div>서울 공통 적용<b>'+(gus.length-n)+'개 구</b></div><div>구별 후보 적용<b>'+n+'개 구</b></div></div>'+
    '<p>비교 가능 거래 '+num(p.matched)+'건'+(n?'<br>구별 후보 적용 · '+p.candidates.map(esc).join(', '):'')+'</p>'+period+rules+'</section>';
 }
 const d=s.decision,fmt=x=>x==null?'집계 전':x.toFixed(4)+'%';
 const status='<p class="autoBadge">'+defaultReason(s)+(d.lastChange?' · 최근 전환 '+fullDay(d.lastChange):'')+'</p>';
 const diff=d.interval?'<p>공통 − 후보 오차율 차이의 '+p.confidence+'% 범위<br>'+d.interval.map(v=>v.toFixed(4)).join(' ~ ')+'%p</p>':'';
 return '<section class="autoReport"><h2>'+esc(gu)+' · '+defaultName(s)+' 적용</h2>'+status+
   '<p>기본 추정가 · '+groupLabel(s.active,true)+'</p>'+coverage(d,p)+
   '<h3>계약 전 예측 오차율</h3><div class="guScore"><div>서울 공통<b>'+fmt(d.commonMAPE)+'</b></div><div>구별 후보<b>'+fmt(d.candidateMAPE)+'</b></div></div>'+
   '<p>공통 · '+groupLabel(m.active,true)+'<br>후보 · '+groupLabel(s.best,true)+'</p>'+diff+period+rules+'</section>';
}

function districtCompare(gu){
 const plan=D.meta.market.plan,all=gu==='서울',s=plan[gu];
 const selector='<label class="guSelect">지역<select id="compareGu">'+['서울',...gus].map(g=>opt(g,g==='서울'?'서울 전체':g)).join('')+'</select></label>';
 const scores=(label,[n,x,y])=>'<tr><th scope="row">'+label+'<small>'+num(n)+'건</small></th><td>'+x.toFixed(4)+'%</td><td>'+y.toFixed(4)+'%</td></tr>';
 const table=rows=>'<table class="guTable"><thead><tr><th>비교 기간</th><th>공통</th><th>후보</th></tr></thead><tbody>'+rows+'</tbody></table>';
 const details=all?[overallTrial("full"),overallTrial("bestNov")]:[s.full,s.bestNov];
 const changes=details[1][2]-details[1][1];
 const note=changes===0?'두 모델의 오차율이 같습니다.':'11월 후보의 오차율이 공통보다 '+Math.abs(changes).toFixed(4)+'%p '+(changes>0?'높습니다.':'낮습니다.');
 const grid=all?'<h3>자치구별 기본 모델</h3><p>지역을 선택하면 실제 계약 전 예측 오차와 전환 기준을 볼 수 있습니다.</p>'+gus.map(g=>{
   const row=plan[g],d=row.decision;
   return '<button class="guList" data-compare-gu="'+g+'"><span>'+g+'<small>'+groupLabel(row.active,true)+'</small></span><span>'+defaultName(row)+'<small>'+num(d.n)+'건</small></span>'+icon('right')+'</button>';
 }).join(''):'<h3>앞선 8개월로만 고른 경우</h3><p>후보 · '+groupLabel(s.candidate,true)+'</p>'+
   table(scores('선정 8개월',s.early)+scores('검증 4개월',s.late))+
   '<p>2025년 11월부터 8개월간 오차가 가장 낮은 조합을 고르고, 2026년 7~10월에 확인했습니다. '+(s.candidate==='RW'?'공통과 같은 조합입니다.':'공통보다 오차가 낮은 달은 각각 '+s.wins[0]+'개월, '+s.wins[1]+'개월입니다.')+'</p>';
 modal('자치구별 모델 검증',selector+autoReport(gu)+(all?grid:'')+'<h3>과거 거래로 확인한 후보 성능</h3>'+table(scores('선정 12개월',details[0])+scores('11월 검증',details[1]))+
   '<p class="guNote">'+note+(details[1][0]<30?' 비교 건수가 30건 미만입니다.':'')+'</p>'+
   '<p>실거래가 대비 평균 절대오차율입니다. 낮을수록 좋습니다. 2025.11~2026.10 거래에서 16가지 조합 중 구별 최저값을 고르고 2026.11.01~11.19 거래로 다시 비교했습니다. 과거 신고 내역을 재구성한 결과입니다.</p>'+
   '<button class="primary" id="viewTrial">'+(trialMode()?'기본 추정가 지도로 돌아가기':'구별 후보 가격 지도 보기')+'</button>'+
   (all?'':grid)+'<p><a target="_blank" rel="noopener" href="https://github.com/hardids/seoul-apt-lab/blob/main/district-validation.md">전체 검증 방법과 결과 ↗</a></p>');
 $('compareGu').value=gu;
 $('compareGu').onchange=()=>districtCompare($('compareGu').value);
 $('content').querySelectorAll('[data-compare-gu]').forEach(el=>el.onclick=()=>districtCompare(el.dataset.compareGu));
 $('viewTrial').onclick=()=>{
   const use=!trialMode();
   $('overlay').close();
   if(gu!=='서울'&&(apt==null||A[apt][0]!==gu)){apt=null;$('gu').value=gu;clearSearch()}
   else if(gu==='서울'){apt=null;$('gu').value='';clearSearch()}
   setMode(use?7:6);
   if(apt==null)focusArea(gu==='서울'?'':gu);
 };
}
