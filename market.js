'use strict';
const marketNames={J:'전세가율',R:'주택담보대출금리',V:'거래량',W:'주간 매매지수'};
function marketLabel(gu){
 const s=D.meta.market.plan[gu];
 return s?groupLabel(trialMode()?s.best:s.active):trialMode()&&gu==='서울'?'구별 최저 오차 조합 · 비교용':groupLabel(D.meta.market.active);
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
 const rule=m.plan[gu],used=k=>trialMode()&&!rule?'구별 적용 상이':(rule?(trialMode()?rule.best:rule.active):m.active).includes(k)?'예측 반영':'참고용';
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
function selectedPrice(row){return row[trialMode()?9:5]}
function trialPrices(gu,base,candidate){
 const s=D.meta.market.plan[gu];
 const price=(name,value,highlight)=>'<div class="guPrice'+(highlight?' guFocus':'')+'"><span>'+name+'</span><b>'+money(value)+'원</b></div>';
 return '<div class="guPair">'+price('기본 추정가',base,!trialMode())+
   price('구별 후보',candidate,trialMode())+
   '<small>'+gu+' 후보 · '+groupLabel(s.best,true)+'</small></div>';
}
function overallTrial(key){
 const entries=Object.values(D.meta.market.plan).map(r=>r[key]);
 const n=entries.reduce((sum,r)=>sum+r[0],0);
 return [n,...[1,2].map(i=>entries.reduce((sum,r)=>sum+r[0]*r[i],0)/n)];
}
function districtIntro(gu){
 const all=gu==='서울',s=D.meta.market.plan[gu];
 const heading=all?'자치구별 모델 비교':esc(gu)+' 모델 비교';
 const lead=all?'12개월간 구별 최저 오차 조합을 고른 뒤 11월 거래로 다시 비교했습니다.':'후보 · '+groupLabel(s.best,true);
 const score=all?overallTrial('bestNov'):s.bestNov;
 return '<div class="guPanel"><div class="between"><h2>'+heading+'</h2><button class="more" id="districtCompare">검증 결과'+icon('right')+'</button></div>'+
   '<p>'+lead+'</p><div class="guScore"><div>기본 오차율<b>'+score[1].toFixed(3)+'%</b></div><div>후보 오차율<b>'+score[2].toFixed(3)+'%</b></div></div>'+
   '<p>2026.11.01~11.19 · '+num(score[0])+'건'+(score[0]<30?' · 표본 부족':'')+'</p></div>';
}
function districtCompare(gu){
 const plan=D.meta.market.plan,all=gu==='서울',s=plan[gu];
 const selector='<label class="guSelect">지역<select id="compareGu">'+['서울',...gus].map(g=>opt(g,g==='서울'?'서울 전체':g)).join('')+'</select></label>';
 const scores=(label,[n,x,y])=>'<tr><th scope="row">'+label+'<small>'+num(n)+'건</small></th><td>'+x.toFixed(4)+'%</td><td>'+y.toFixed(4)+'%</td></tr>';
 const table=rows=>'<table class="guTable"><thead><tr><th>비교 기간</th><th>기본</th><th>후보</th></tr></thead><tbody>'+rows+'</tbody></table>';
 const forward=all?null:D.audit.districtTests?.[gu]?.[s.best];
 const observed=all?'':'<h3>계약 전 예측 비교</h3>'+(forward?
   table(scores('신고 거래',forward))+'<p>같은 단지·면적·층 구간의 계약일 직전 두 가격을 중개거래와 비교합니다.</p>':
   '<p>두 가격을 저장한 다음 날부터 체결된 중개거래가 신고되면 비교합니다.</p>');
 const summary=all?'<h2>서울 25개 구</h2><p>모든 구에서 금리와 주간 지수를 사용하는 기본 모델을 유지합니다. 구별 후보는 비교용입니다.</p>':
   '<h2>'+esc(gu)+'</h2><p>기본 · '+groupLabel(s.active,true)+'<br>후보 · '+groupLabel(s.best,true)+'</p>';
 const details=all?[overallTrial("full"),overallTrial("bestNov")]:[s.full,s.bestNov];
 const changes=details[1][2]-details[1][1];
 const note=changes===0?'두 모델의 오차율이 같습니다.':'11월 후보의 오차율이 기본보다 '+Math.abs(changes).toFixed(4)+'%p '+(changes>0?'높습니다.':'낮습니다.');
 const grid=all?'<h3>구별 후보와 11월 오차율</h3><p>행을 누르면 검증 기간별 결과가 열립니다.</p>'+gus.map(g=>{
   const row=plan[g],v=row.bestNov;
   return '<button class="guList" data-compare-gu="'+g+'"><span>'+g+'<small>'+groupLabel(row.best,true)+'</small></span><span>'+v[2].toFixed(3)+'%<small>'+num(v[0])+'건</small></span>'+icon('right')+'</button>';
 }).join(''):'<h3>앞선 8개월로만 고른 경우</h3><p>후보 · '+groupLabel(s.candidate,true)+'</p>'+
   table(scores('선정 8개월',s.early)+scores('검증 4개월',s.late))+
   '<p>2025년 11월부터 8개월간 오차가 가장 낮은 조합을 고르고, 2026년 7~10월에 확인했습니다. '+(s.candidate==='RW'?'기본과 같은 조합입니다.':'기본보다 오차가 낮은 달은 각각 '+s.wins[0]+'개월, '+s.wins[1]+'개월입니다.')+'</p>';
 modal('자치구별 모델 검증',selector+summary+table(scores('선정 12개월',details[0])+scores('11월 검증',details[1]))+
   '<p class="guNote">'+note+(details[1][0]<30?' 비교 건수가 30건 미만입니다.':'')+'</p>'+
   '<p>실거래가 대비 평균 절대오차율입니다. 낮을수록 좋습니다. 2025.11~2026.10 거래에서 16가지 조합 중 구별 최저값을 고르고 2026.11.01~11.19 거래로 다시 비교했습니다. 과거 신고 내역을 재구성한 결과입니다.</p>'+
   '<button class="primary" id="viewTrial">'+(trialMode()?'기본 추정가 지도로 돌아가기':'구별 후보 가격 지도 보기')+'</button>'+
   observed+grid+'<p><a target="_blank" rel="noopener" href="https://github.com/hardids/seoul-apt-lab/blob/main/district-validation.md">전체 검증 방법과 결과 ↗</a></p>');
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
