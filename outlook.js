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
function projectedPrice(id,base,months){
 if(!months)return base;
 const factor=periodFor(months).districts[A[id][0]].factor;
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
function outlookHelp(gu=''){
 const data=D.meta.outlook;
 if(!data)return '';
 const district=gu&&gu!=='서울'?gu:'';
 const body=horizons.slice(1).map(m=>{
  const p=periodFor(m),stats=district?p.districts[district]:p;
  return '<tr><th scope="row">'+horizonLabel(m)+'</th><td>'+p.origins+'회</td><td class="blue">'+stats.mape.toFixed(2)+'%</td><td>'+stats.flat.toFixed(2)+'%</td></tr>';
 }).join('');
 return '<h3>시점별 예측가 계산</h3><p>현재 추정가는 단지·전용면적·층 구간별로 계산합니다. 여기에 자치구 매매지수의 예상 변동률을 곱합니다. 같은 구에는 같은 변동률을 적용합니다. 단지별 개발 계획이나 미래의 금리·정책 변화는 따로 예측하지 않습니다.</p>'+
  '<p><a href="https://www.reb.or.kr/r-one/portal/bbs/rpt/selectBulletinPage.do?bbsCd=RPT&amp;seq=3140" target="_blank" rel="noopener">한국부동산원 주간 아파트 매매가격지수 ↗</a><br>'+
  fullDay(data.firstWeek)+' ~ '+fullDay(data.lastWeek)+' · '+num(data.weeks)+'주 · '+fullDay(data.published)+' 공표</p>'+
  '<p>서울과 자치구의 최근 1·3·12개월 지수 변화를 바탕으로 3·12·24개월 후의 변동률을 각각 학습합니다.</p>'+
  '<h3>'+esc(district||'서울 25개 구')+' 지수 예측 검증</h3>'+
  '<p>2018년부터 매달 첫 조사 주에 당시까지의 자료로 다시 학습했습니다. 표는 이후 지수에 대한 평균 절대오차율입니다. 지수가 그대로인 경우와 비교하며, 낮을수록 좋습니다.</p>'+
  '<table class="outlookScores"><thead><tr><th>시점</th><th>검증 월</th><th>지수 예측</th><th>변동 없음</th></tr></thead><tbody>'+body+'</tbody></table>'+
  '<p>검증 기간이 겹치며 사후 수정된 지수를 포함할 수 있습니다. 개별 아파트의 미래 실거래가 오차는 아직 확인되지 않았습니다.</p>'+
  '<h3>참고 범위 읽는 법</h3><p>해당 구의 과거 지수 예측에서 실제 지수가 예측값에서 벗어난 비율의 80번째 백분위를 예측가 양쪽에 적용합니다. 현재 추정가의 오차는 포함하지 않으며 실제 거래가가 이 범위에 들어올 확률을 보장하지 않습니다.</p>';
}
function outlookNote(gu){
 return '<details class="outlookNote"><summary>예측 방법과 지수 오차'+icon('right')+'</summary><div>'+outlookHelp(gu)+'</div></details>';
}
function outlookSummary(ids,mid,gu){
 const m=currentHorizon();
 if(!m)return '<div class="mixNote">'+mixLabel()+'</div>';
 const baseline=median(ids.map(id=>chosen.get(id)[5]));
 return '<div class="forecastBase">같은 조건의 현재 추정가 중앙값 <b>'+money(baseline)+'원</b> 대비 <b>'+
  signedChange(mid/baseline)+'</b></div><div class="forecastCaption">현재 추정가에 각 구의 예상 변동률을 적용했습니다. 개별 단지의 미래 가격은 달라질 수 있습니다.</div>'+outlookNote(gu);
}
function forecastSteps(id,base,selected,context){
 const gu=A[id][0];
 const options=horizons.map(m=>{
  const value=projectedPrice(id,base,m);
  return '<button type="button" data-'+context+'="'+m+'" aria-pressed="'+(selected===m)+'">'+
   '<span>'+horizonLabel(m)+'<small>'+targetMonth(m)+'</small></span><b>'+money(value)+'원</b>'+
   '<span class="priceChange">'+(m?signedChange(periodFor(m).districts[gu].factor/D.meta.outlook.scale):'기준')+'</span></button>';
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
  const stats=periodFor(months).districts[gu],spread=stats.error80/100;
  body='<div class="forecastBase">'+esc(gu)+' 예상 변동률 <b>'+signedChange(stats.factor/D.meta.outlook.scale)+'</b> · 현재 추정가 대비</div>'+
   '<div class="forecastBand"><small>과거 지수 오차를 반영한 참고 범위</small><b>'+money(value*(1-spread))+' ~ '+money(value*(1+spread))+'원</b></div>';
 }
 if(!trial&&D.meta.outlook){
  body+=forecastSteps(id,base,months,context)+
   '<div class="forecastCaption">같은 구에 동일한 변동률을 적용합니다. 실제 거래가는 참고 범위를 벗어날 수 있습니다.</div>'+
   outlookNote(gu);
 }
 body+=future?'<details class="outlookNote"><summary>현재 추정가 구성'+icon('right')+'</summary>'+detail+'</details>':detail;
 return '<div class="box forecastBox"><small>'+stamp+' · '+title+'</small><strong class="hero blue">'+money(value)+'원</strong>'+unit+body+'</div>';
}
