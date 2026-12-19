'use strict';

// Current appraisals stay in est. Only the explicit future view applies a multiplier.
let horizon=0;
const horizons=[0,3,12,24];
const horizonLabel=m=>({0:'현재 추정',3:'3개월 뒤',12:'1년 뒤',24:'2년 뒤'})[m];
const currentHorizon=()=>model===6&&!trialMode()?horizon:0;
const periodFor=m=>D.meta.outlook.periods[m];
const targetMonth=m=>fullDay(m?periodFor(m).target:D.meta.last).slice(0,7);
const signedChange=ratio=>{
 const pct=+(100*(ratio-1)).toFixed(2);
 return (pct>0?'+':'')+pct.toFixed(2)+'%';
};
const districtFactor=(id,m)=>periodFor(m).districts[A[id][0]].factor;
const forecastFactor=(id,m)=>D.complexOutlook?.[id]?.factors?.[m]??districtFactor(id,m);
function points(value){
 const pct=+(100*value/D.meta.outlook.scale).toFixed(2);
 if(pct===0&&value)return '약 0%p';
 return (pct>0?'+':'')+pct.toFixed(2)+'%p';
}
function complexDetails(id,base,m){
 const local=D.complexOutlook?.[id],gu=esc(A[id][0]),scale=D.meta.outlook.scale;
 const ref=districtFactor(id,m),factor=forecastFactor(id,m);
 if(!local)return '<div class="forecastBase">'+gu+' 예상 변동률 <b>'+signedChange(ref/scale)+'</b> · 현재 추정가 대비</div>';
 const values=local.effects[m],max=Math.max(1,...values.map(Math.abs));
 const meters=subwayMeters(id),count=individualHouseholds(id),year=A[id][4];
 const trend=local.pairs?(local.years===2?'2년 연평균 ':'전년 대비 ')+signedChange(1+local.trend/100):'비교 거래 부족';
 const sources=[
  ['실거래 추이',trend,local.pairs],
  ['역 거리',meters==null?'거리 미확인':'직선 '+num(meters)+'m',meters!=null],
  ['세대수',count?num(count)+'세대':householdText(id),count],
  ['준공연도',year?year+'년':'연도 미확인',year],
  ['㎡당 가격',local.sales?'최근 '+num(local.sales)+'건':'거래 부족',local.sales]
 ];
 const rows=sources.map(([title,label,used],j)=>{
  const v=values[j],size=Math.abs(v)/max*50;
  return '<div class="effectRow"><span>'+title+'<small>'+esc(label)+'</small></span>'+
   '<i aria-hidden="true"><i class="'+(v<0?'down':'up')+'" style="width:'+size+'%"></i></i>'+
   '<b>'+(used?points(v):'미반영')+'</b></div>';
 }).join('');
 const dates=fullDay(D.meta.complexOutlook.trendThrough);
 const note=local.pairs?'전용면적과 층 구간이 일치하는 거래 '+num(local.pairs)+'쌍을 비교했습니다.':'같은 면적과 층 구간의 비교 거래가 없어 실거래 추이는 반영하지 않았습니다.';
 return '<div class="localRates"><span>이 단지 <b>'+signedChange(factor/scale)+'</b></span>'+
  '<span>'+gu+' 기준 <b>'+signedChange(ref/scale)+'</b></span></div>'+
  '<details class="outlookNote adjustments"><summary>단지별 조정 내역 <b>'+points(factor-ref)+'</b>'+icon('right')+'</summary>'+
  '<div class="forecastCaption">'+gu+' 변동률만 적용하면 <b>'+money(base*ref/scale)+'원</b>입니다.</div>'+
  '<div class="effectRows">'+rows+'</div><p>'+dates+' 기준 · '+note+'</p>'+
  '<p>막대는 자치구 전망에서 각 항목이 조정한 폭(%p)입니다. 다른 조건을 함께 고려한 모델의 추정치로, 인과관계를 뜻하지 않습니다.</p></details>';
}
function projectedPrice(id,base,months){
 if(!months)return base;
 const factor=forecastFactor(id,months);
 return Math.round(base*factor/D.meta.outlook.scale);
}
function initOutlook(){
 const toggle=$('forecastSwitch');
 toggle.disabled=false;
 toggle.onchange=()=>setMode(toggle.checked?6:4,toggle.checked?3:0);
 for(const b of $('horizons').querySelectorAll('button')){
  const months=+b.dataset.months;
  if(months&&!D.meta.outlook?.periods?.[months]){b.hidden=true;continue}
  b.title=targetMonth(months)+' '+horizonLabel(months);
  b.onclick=()=>setMode(6,months);
 }
}
function syncOutlook(){
 const toggle=$('forecastSwitch');
 if(!toggle)return;
 const active=model===6&&!trialMode();
 toggle.checked=active;
 $('horizons').hidden=!active||!D.meta.outlook;
 for(const b of $('horizons').querySelectorAll('button')){
  b.setAttribute('aria-pressed',active&&+b.dataset.months===horizon);
 }
}
function complexHelp(){
 const data=D.meta.complexOutlook;
 if(!data)return '';
 const rows=horizons.slice(1).map(m=>{
  const s=data.periods[m].validation;
  return '<tr><th scope="row">'+horizonLabel(m)+'</th><td>'+num(s.n)+'</td><td>'+s.mape.toFixed(3)+'%</td><td>'+s.baseline.toFixed(3)+'%</td></tr>';
 }).join('');
 return '<h3>단지별 변동률 계산</h3><p>서울과 자치구의 매매지수 전망에 단지별 조정 폭을 더합니다. 같은 단지의 면적·층 구간에는 같은 변동률을 적용합니다.</p>'+
  '<p>가까운 역까지의 직선거리, 세대수, 준공 후 연수, ㎡당 실거래가와 가격 추이를 같은 구 안에서 비교합니다. 자료가 적으면 조정 폭을 줄입니다. 통합 세대수는 제외합니다.</p>'+
  '<p>'+fullDay(data.trendThrough)+'까지 최근 1년과 직전 1년의 전용면적·층 구간별 중개거래 중앙값을 비교합니다. 비교가 어려우면 2년 전 대비 연평균 변동률을 씁니다. '+num(data.complexes)+'곳 중 '+num(data.matched)+'곳에서 추이를 확인했습니다.</p>'+
  '<h3>단지별 변동률 검증 · 서울 전체</h3><p>2018년부터 분기별로 학습을 반복해, 같은 단지·면적·층 구간의 실제 가격 변화를 비교했습니다. 표는 가격 변동 배율의 평균 절대오차율입니다. 낮을수록 좋습니다.</p>'+
  '<table class="outlookScores"><thead><tr><th>시점</th><th>단지·분기</th><th>단지별</th><th>구 기준</th></tr></thead><tbody>'+rows+'</tbody></table>'+
  '<p>기존 구 기준보다 정확도가 개선되지는 않았습니다. 과거에도 현재의 역 거리·세대수 정보를 적용했고, 검증 기간은 일부 겹칩니다. 현재 추정가 자체의 오차는 포함되지 않습니다.</p>'+
  '<p>단지별 모형의 학습 자료는 <a href="https://rt.molit.go.kr/pt/xls/xls.do?mobileAt=" target="_blank" rel="noopener">국토교통부 실거래가 공개시스템 ↗</a>의 '+fullDay(data.first)+' ~ '+fullDay(data.last)+' 계약입니다. 단지 추이는 서울시 자료로 매일 갱신합니다.</p>';
}
function outlookHelp(gu=''){
 const data=D.meta.outlook;
 if(!data)return '';
 const district=gu&&gu!=='서울'?gu:'';
 const body=horizons.slice(1).map(m=>{
  const p=periodFor(m),stats=district?p.districts[district]:p;
  return '<tr><th scope="row">'+horizonLabel(m)+'</th><td>'+p.origins+'회</td><td class="blue">'+stats.mape.toFixed(2)+'%</td><td>'+stats.flat.toFixed(2)+'%</td></tr>';
 }).join('');
 return complexHelp()+'<h3>자치구 기준 계산</h3><p>현재 추정가는 단지·전용면적·층 구간별로 계산합니다. 미래 가격은 현재 추정가에 시점별 예상 변동률을 적용합니다. 단지별 개발 계획이나 미래의 금리·정책 변화는 따로 예측하지 않습니다.</p>'+
  '<p><a href="https://www.reb.or.kr/r-one/portal/bbs/rpt/selectBulletinPage.do?bbsCd=RPT&amp;seq=3140" target="_blank" rel="noopener">한국부동산원 주간 아파트 매매가격지수 ↗</a><br>'+
  fullDay(data.firstWeek)+' ~ '+fullDay(data.lastWeek)+' · '+num(data.weeks)+'주 · '+fullDay(data.published)+' 공표</p>'+
  '<p>서울과 자치구의 최근 1·3·12개월 지수 변화를 바탕으로 3·12·24개월 후의 변동률을 각각 학습합니다.</p>'+
  '<h3>'+esc(district||'서울 25개 구')+' 지수 예측 검증</h3>'+
  '<p>2018년부터 매달 첫 조사 주에 당시까지의 자료로 다시 학습했습니다. 표는 이후 지수에 대한 평균 절대오차율입니다. 지수가 그대로인 경우와 비교하며, 낮을수록 좋습니다.</p>'+
  '<table class="outlookScores"><thead><tr><th>시점</th><th>검증 월</th><th>지수 예측</th><th>변동 없음</th></tr></thead><tbody>'+body+'</tbody></table>'+
  '<p>검증 기간이 겹치며 사후 수정된 지수를 포함할 수 있습니다. 개별 아파트의 미래 실거래가 오차는 아직 확인되지 않았습니다.</p>'+
  '<h3>참고 범위 읽는 법</h3><p>'+(D.meta.complexOutlook?'서울 전체 과거 단지별 검증에서 실제 가격 변동 배율이 예측값에서 벗어난 비율':'해당 구의 과거 지수가 예측값에서 벗어난 비율')+'의 80번째 백분위를 예측가 양쪽에 적용합니다. 현재 추정가의 오차는 포함하지 않으며 실제 거래가가 이 범위에 들어올 확률을 보장하지 않습니다.</p>';
}
function outlookNote(gu){
 return '<details class="outlookNote"><summary>예측 방법과 과거 오차'+icon('right')+'</summary><div>'+outlookHelp(gu)+'</div></details>';
}
function outlookSummary(ids,mid,gu){
 const m=currentHorizon();
 if(!m)return '<div class="mixNote">'+mixLabel()+'</div>';
 const baseline=median(ids.map(id=>chosen.get(id)[5]));
 return '<div class="forecastBase">같은 조건의 현재 추정가 중앙값 <b>'+money(baseline)+'원</b> 대비 <b>'+
  signedChange(mid/baseline)+'</b></div><div class="forecastCaption">'+(D.meta.complexOutlook?'자치구 전망에 각 단지의 거래 추이와 특성을 반영했습니다.':'각 구의 예상 변동률을 적용했습니다.')+' 실제 거래가는 달라질 수 있습니다.</div>'+outlookNote(gu);
}
function forecastSteps(id,base,selected,context){
 const options=horizons.map(m=>{
  const value=projectedPrice(id,base,m);
  return '<button type="button" data-'+context+'="'+m+'" aria-pressed="'+(selected===m)+'">'+
   '<span>'+horizonLabel(m)+'<small>'+targetMonth(m)+'</small></span><b>'+money(value)+'원</b>'+
   '<span class="priceChange">'+(m?signedChange(forecastFactor(id,m)/D.meta.outlook.scale):'기준')+'</span></button>';
 }).join('');
 return '<div class="forecastSteps" role="group" aria-label="시점별 가격 비교">'+options+'</div>';
}
function forecastBox(id,row,months,context){
 const [area,band,n,,,base,light,tab,common,candidate]=row,gu=A[id][0];
 const trial=trialMode(),future=!trial&&months>0;
 const value=trial?candidate:projectedPrice(id,base,months);
 const title=trial?'구별 후보 · 비교용':future?horizonLabel(months)+' 예측가':'현재 추정가';
 const stamp=future?targetMonth(months):fullDay(D.meta.last);
 const unit=context==='mapstep'?'<div class="meta">전용 '+sqmText(area)+'㎡ '+typeMarkup(id,area,true)+' · '+bands[band]+' · 비교 거래 '+n+'건</div>':'';
 const detail=(trial?'':mixPrices(light,tab))+trialPrices(gu,common,candidate);
 let body='';
 if(future){
  const stats=D.meta.complexOutlook?.periods[months].validation??periodFor(months).districts[gu],spread=stats.error80/100;
  body=complexDetails(id,base,months)+
   '<div class="forecastBand"><small>과거 오차를 반영한 참고 범위</small><b>'+money(value*(1-spread))+' ~ '+money(value*(1+spread))+'원</b></div>';
 }
 if(!trial&&D.meta.outlook){
  body+=forecastSteps(id,base,months,context)+
   '<div class="forecastCaption">'+(D.meta.complexOutlook?'단지별 조정으로 과거 오차가 줄어들지는 않았습니다.':'구별 전망을 적용했습니다.')+' 실제 거래가는 참고 범위를 벗어날 수 있습니다.</div>'+
   outlookNote(gu);
 }
 body+=future?'<details class="outlookNote"><summary>현재 추정가 구성'+icon('right')+'</summary>'+detail+'</details>':detail;
 return '<div class="box forecastBox"><small>'+stamp+' · '+title+'</small><strong class="hero blue">'+money(value)+'원</strong>'+unit+body+'</div>';
}
