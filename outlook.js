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
const correctionFor=(id,m)=>Number(m)===24?D.complexOutlook?.[id]?.correction24:null;
function forecastFactor(id,m){
 const correction=correctionFor(id,m);
 // The candidate is already the final multiplier, net of the selected model's adjustment.
 if(correction?.applied===true)return correction.candidateFactor;
 return D.complexOutlook?.[id]?.factors?.[m]??districtFactor(id,m);
}
function points(value){
 const pct=+(100*value/D.meta.outlook.scale).toFixed(2);
 if(pct===0&&value)return '약 0%p';
 return (pct>0?'+':'')+pct.toFixed(2)+'%p';
}
const outlookChoice=(gu,m)=>D.meta.complexOutlook?.selection?.periods[m]?.districts[gu];
const approach={district:'자치구 기준',complex:'단지 특성',macro:'금리·심리와 단지',cycle:'금리·심리·거래량과 단지',regional:'지역 수급과 단지'};
function regionalNote(pick,gu){
 if(pick.active!=='regional')return '';
 const r=pick.regional,when=String(r.month),last=r.recent.mape;
 const compare=pick.source==='forward'?'':'<p>최근 검증 8개 분기에서 기존 모형의 오차율은 '+last.incumbent.toFixed(2)+'%, 지역 수급 모형은 '+last.regional.toFixed(2)+'%였습니다.</p>';
 return compare+'<p><b>'+esc(gu)+' · '+when.slice(0,4)+'년 '+Number(when.slice(4))+'월 기준</b><br>아파트 전세가율 '+r.ratio.toFixed(2)+'% · 미분양 주택 '+num(r.unsold)+'호 · 12개월 순이동 '+(r.net>0?'+':'')+num(r.net)+'명</p>';
}
function choiceNote(gu,m){
 const pick=outlookChoice(gu,m);
 if(!pick)return '';
 const sel=D.meta.complexOutlook.selection,used=pick.active;
 const actual=pick.source==='forward',regional=used==='regional';
 const score=actual?(regional?pick.forward.paired:pick.forward):pick.history;
 const rows=Object.keys(score.mape).map(k=>{
  const off=!sel.signals&&['cycle','macro'].includes(k);
  return '<tr'+(used===k?' class="winner"':'')+'><th scope="row">'+approach[k]+(used===k?' · 적용':off?' · 보류':'')+'</th>'+
   '<td>'+score.mape[k].toFixed(2)+'%</td><td>'+score.quarterly[k].toFixed(2)+'%</td></tr>';
 }).join('');
 const why=regional?'기존 모형보다 전체 오차가 '+(score.mape[pick.regional.previous]-score.mape[used]).toFixed(2)+'%p 낮고 분기 평균 오차도 줄었습니다.':
  pick.source==='insufficient'?'비교 표본이 부족해 자치구 기준을 유지합니다.':
  used==='district'?'두 오차 기준을 모두 통과한 후보가 없어 자치구 기준을 유지합니다.':
  '자치구 기준보다 전체 오차가 '+(score.mape.district-score.mape[used]).toFixed(2)+'%p 낮고 분기 평균 오차도 줄었습니다.';
 return '<details class="outlookNote modelPick"><summary><span>'+esc(gu)+' 적용 모형</span><b>'+approach[used]+'</b>'+icon('right')+'</summary>'+
  '<p>'+why+'</p>'+regionalNote(pick,gu)+'<table class="outlookScores"><thead><tr><th>모형</th><th>전체 오차</th><th>분기 평균</th></tr></thead><tbody>'+rows+'</tbody></table>'+
  '<p>'+horizonLabel(m)+' · '+score.quarters+'개 분기 · '+num(score.n)+(actual?'건의 공개 예측가와 실거래가를 비교했습니다.':'개 단지·분기의 과거 가격 변동 배율을 비교했습니다.')+
  ' 전체 오차는 평균 절대오차율이고, 분기 평균은 각 분기의 오차에 같은 비중을 둡니다.</p>'+
  (actual?'':'<p>공개 후 검증 '+num(pick.forward.n)+'건 · '+pick.forward.quarters+'개 분기. '+sel.minForward[0]+'개 분기와 '+sel.minForward[1]+'건을 모두 채우면 실거래가 오차로 선택합니다.</p>')+
  (!sel.signals?'<p>최신 시장 지표를 확인할 수 없어 해당 후보를 보류했습니다.</p>':'')+'</details>';
}
function marketText(info,cycle){
 const turnover=signedChange(info.volume/info.prior);
 return '기준금리 '+info.rate.toFixed(2)+'% · 1년간 '+(info.change>0?'+':'')+info.change.toFixed(2)+'%p · 주택가격전망 CSI '+info.csi+' · 1년 기대인플레이션 '+info.inflation.toFixed(1)+'%'+
  (cycle?' · 서울 2년 가격 변화 '+signedChange(Math.exp(info.growth))+' · 최근 반년 거래량은 전년 동기 대비 '+turnover:'');
}
function correctionNote(id,base,m){
 const c=correctionFor(id,m);
 if(!c)return '';
 const risk=D.meta.complexOutlook?.selection?.risk24,signal=risk?.signal;
 if(c.applied===true&&c.candidateFactor!==c.baselineFactor){
  const before=Math.round(base*c.baselineFactor/D.meta.outlook.scale);
  return '<div class="forecastBase">과열·거래 감소·주담대 금리 상승으로 <b>'+points(c.candidateFactor-c.baselineFactor)+
   '</b> 추가 조정 · 보정 전 '+money(before)+'원</div>';
 }
 if(!risk?.enabled||!signal)return '';
 const reason=signal.excess<=0?'과열 신호 없음':signal.thin<=0?'거래량 감소 없음':
  signal.shock<=0?'주담대 금리 상승 없음':'기존 전망 유지';
 return '<div class="forecastCaption">2년 전망 추가 조정 없음 · '+reason+'</div>';
}
function complexDetails(id,base,m){
 const local=D.complexOutlook?.[id],gu=esc(A[id][0]),scale=D.meta.outlook.scale;
 const ref=districtFactor(id,m),factor=forecastFactor(id,m);
 if(!local)return '<div class="forecastBase">'+gu+' 예상 변동률 <b>'+signedChange(ref/scale)+'</b> · 현재 추정가 대비</div>';
 const rule=outlookChoice(A[id][0],m);
 const correction=correctionNote(id,base,m);
 if(rule?.active==='district'){
  const label=factor===ref?gu+' 예상 변동률 <b>'+signedChange(ref/scale)+'</b> · 단지별 조정 없음':
   '최종 변동률 <b>'+signedChange(factor/scale)+'</b> · '+gu+' 기준 '+signedChange(ref/scale);
  return '<div class="forecastBase">'+label+'</div>'+correction+choiceNote(A[id][0],m);
 }
 const values=local.effects[m],max=Math.max(1,...values.map(Math.abs));
 const market=rule&&['macro','cycle','regional'].includes(rule.active)?
  '<div class="marketEffect"><b>시장 전망 반영 '+points(local.market[m])+'</b><p>'+marketText(D.meta.complexOutlook.selection.signals,rule.active!=='macro')+
  (rule.active==='regional'?' · 전세가율, 미분양, 순이동 포함':'')+'</p></div>':'';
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
  '<span>'+gu+' 기준 <b>'+signedChange(ref/scale)+'</b></span></div>'+correction+
  '<details class="outlookNote adjustments"><summary>단지별 조정 내역 <b>'+points(factor-ref)+'</b>'+icon('right')+'</summary>'+
  '<div class="forecastCaption">'+gu+' 변동률만 적용하면 <b>'+money(base*ref/scale)+'원</b>입니다.</div>'+
  market+(factor!==local.factors[m]?'<div class="marketEffect"><b>2년 전망 추가 보정 '+points(factor-local.factors[m])+'</b></div>':'')+
  '<div class="effectRows">'+rows+'</div><p>'+dates+' 기준 · '+note+'</p>'+
  '<p>막대는 단지 특성별 조정 폭(%p)입니다. 각 항목이 가격에 미치는 인과관계를 뜻하지 않습니다.</p></details>'+choiceNote(A[id][0],m);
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
function correctionHelp(risk){
 if(!risk)return '';
 const v=risk.validation;
 const change=r=>r.old.toFixed(3)+'% → '+r.new.toFixed(3)+'%';
 const scores=v?.full&&v.recent?' 평균 절대오차율은 전체 '+change(v.full)+', 최근 8개 분기 '+change(v.recent)+'였습니다.':'';
 const s=risk.signal;
 const rate=risk.enabled&&Number.isFinite(s?.shock)&&Number.isFinite(s.mortgage)&&Number.isFinite(s.rateMonth)?
  '<p>'+Math.floor(s.rateMonth/100)+'년 '+(s.rateMonth%100)+'월 주담대 금리 '+s.mortgage.toFixed(2)+'% · 6개월 전 대비 '+(s.shock>0?'+':'')+s.shock.toFixed(2)+'%p</p>':
  risk.enabled?'':'<p>현재는 추가 보정을 적용하지 않습니다.</p>';
 const grade=risk.forward?.exact?.full;
 const live=grade?.complexIssues?'실제 공개 예측가의 2년 뒤 당일 평균 절대오차율은 '+grade.publishedMAPE.toFixed(2)+'%입니다.':
  '실제 공개 예측가의 2년 성적은 아직 집계 전입니다.';
 return '<h3>2년 뒤 · 시장 과열과 대출 부담 보정</h3>'+
  '<p>서울 집값이 기대 물가상승률보다 빠르게 오르고 거래량이 줄면서 주택담보대출 금리가 오르면 2년 전망을 낮춥니다. 기존 모형에서 이미 낮춘 만큼은 제외합니다.</p>'+rate+
  '<p>과거 28개 분기 첫날마다 당시 실거래로 기준가를 추정해 예측하고, 정확히 24개월 뒤 그날의 실거래가와 비교했습니다.'+scores+
  ' 최근 8개 분기 중 예측값이 바뀐 분기는 2개입니다. <a href="https://github.com/hardids/seoul-apt-lab/blob/main/risk-validation.md" target="_blank" rel="noopener">검증 결과와 한계 ↗</a></p>'+
  '<p>'+live+' 기존 모형을 고르는 전후 45일 비교와 별도로, 공개일에서 24개월 뒤 당일 거래와 그날부터 30일간의 거래를 각각 평가합니다.</p>';
}
function selectionHelp(s){
 const long=s.periods[24],regional=long.regional;
 const body=horizons.slice(1).map(m=>{
  const r=s.periods[m].replay;
  return '<tr><th scope="row">'+horizonLabel(m)+'</th><td>'+num(r.n)+'</td><td class="blue">'+r.selected.toFixed(2)+'%</td><td>'+r.district.toFixed(2)+'%</td></tr>';
 }).join('');
 const info=s.signals;
 return '<h3>구별·시점별 모형 선택</h3><p>자치구 전망, 단지 특성 반영, 금리·심리 추가, 거래량까지 추가한 모형을 비교합니다. 구별로 '+s.minHistory[0]+'개 분기와 '+num(s.minHistory[1])+'개 단지·분기 이상을 확인합니다. 자치구 기준보다 평균 절대오차율이 '+s.minGain+'%p 이상 낮고 분기 평균도 개선된 후보 중 전체 오차가 가장 작은 모형을 씁니다.</p>'+
 '<p>공개한 예측가도 목표일 전후 45일의 같은 단지·면적·층 구간 중개거래와 대조합니다. 비교 기간 종료 후 30일이 지나고 '+s.minForward[0]+'개 분기, '+s.minForward[1]+'건 이상이면 이 결과로 다시 선택합니다. 기준을 넘는 후보가 없으면 자치구 전망을 씁니다.</p>'+
 '<h3>자동 선택을 과거에 적용한 결과</h3><p>서울 전체 · 2018년부터 분기별로 당시 결과가 나온 사례만 사용해 모형을 골랐습니다. 같은 단지·면적·층 구간의 가격 변동 배율에 대한 평균 절대오차율입니다.</p>'+
 '<table class="outlookScores"><thead><tr><th>시점</th><th>단지·분기</th><th>자동 선택</th><th>구 기준</th></tr></thead><tbody>'+body+'</tbody></table>'+
 (regional?'<h3>2년 뒤 · 지역 수급 반영 '+regional.active+'개 구</h3><p>금리·심리·거래량에 전세가율, 미분양 주택, 인구이동을 추가했습니다. 전체 기간과 최근 8개 분기 모두에서 기존 방식보다 오차가 줄어든 구만 적용 대상으로 삼았습니다. 입주예정 물량은 최근 오차가 커져 제외했습니다.</p>'+
 '<p>자동 선택을 재현한 서울 전체 오차율은 기존 '+long.replay.previous.toFixed(4)+'%에서 '+long.replay.selected.toFixed(4)+'%로 바뀌었습니다. <a href="https://github.com/hardids/seoul-apt-lab/blob/main/regional-validation.md" target="_blank" rel="noopener">구별 비교 결과와 자료 출처 ↗</a></p>':'')+
 '<p>현재 추정가의 오차는 포함되지 않습니다. 검증 기간이 겹치고, 변수 선정 과정에서도 이 자료를 검토했습니다. 앞으로도 오차가 줄어든다는 보장은 없습니다.</p>'+
 correctionHelp(s.risk24)+
 '<h3>시장 지표</h3>'+(info?'<p>'+marketText(info,true)+'</p><p>한국은행 <a target="_blank" rel="noopener" href="https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&amp;menuNo=200656">기준금리</a> '+fullDay(info.policyDay)+' 변경 · <a target="_blank" rel="noopener" href="https://www.bok.or.kr/portal/bbs/B0000501/view.do?menuNo=201263&amp;nttId='+Number(info.ref)+'">소비자동향조사</a> '+fullDay(info.published)+' 발표</p>':'<p>시장 지표를 확인할 수 없어 두 후보를 보류했습니다.</p>')+
 '<p>금리와 기대심리로 서울 전체의 가격 변화를 추정해 구 전망과 절반씩 섞습니다. 거래량을 쓰는 모형은 2년간 가격이 물가 기대치보다 많이 오르고 최근 거래가 줄면 상승 전망을 낮춥니다. <a target="_blank" rel="noopener" href="https://github.com/hardids/seoul-apt-lab/blob/main/horizon-research.md">연구 근거와 검증 방법 ↗</a></p>';
}
function complexHelp(){
 const data=D.meta.complexOutlook;
 if(!data)return '';
 return (data.selection?selectionHelp(data.selection):'')+'<h3>단지별 변동률 계산</h3>'+
  '<p>가까운 역까지의 직선거리, 세대수, 준공 후 연수, ㎡당 실거래가와 가격 추이를 같은 구 안에서 비교합니다. 자료가 적으면 조정 폭을 줄입니다. 통합 세대수는 제외합니다.</p>'+
  '<p>'+fullDay(data.trendThrough)+'까지 최근 1년과 직전 1년의 전용면적·층 구간별 중개거래 중앙값을 비교합니다. 비교가 어려우면 2년 전 대비 연평균 변동률을 씁니다. '+num(data.complexes)+'곳 중 '+num(data.matched)+'곳에서 추이를 확인했습니다.</p>'+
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
  '<p>검증 기간이 겹치며 사후 수정된 지수를 포함할 수 있습니다. 이 표는 자치구 지수에 대한 검증입니다.</p>'+
  '<h3>참고 범위 읽는 법</h3><p>'+(D.meta.complexOutlook?'선택한 모형의 서울 전체 과거 검증에서 실제 가격 변동 배율이 예측값에서 벗어난 비율':'해당 구의 과거 지수가 예측값에서 벗어난 비율')+'의 80번째 백분위를 예측가 양쪽에 적용합니다. 현재 추정가의 오차는 포함하지 않으며 실제 거래가가 이 범위에 들어올 확률을 보장하지 않습니다.</p>';
}
function outlookNote(gu){
 return '<details class="outlookNote"><summary>예측 방법과 과거 오차'+icon('right')+'</summary><div>'+outlookHelp(gu)+'</div></details>';
}
function outlookSummary(ids,mid,gu){
 const m=currentHorizon();
 if(!m)return '<div class="mixNote">'+mixLabel()+'</div>';
 const baseline=median(ids.map(id=>chosen.get(id)[5]));
 return '<div class="forecastBase">같은 조건의 현재 추정가 중앙값 <b>'+money(baseline)+'원</b> 대비 <b>'+
  signedChange(mid/baseline)+'</b></div><div class="forecastCaption">'+(D.meta.complexOutlook?.selection?'구와 시점별로 과거 오차를 비교해 모형을 선택했습니다.':'각 구의 예상 변동률을 적용했습니다.')+' 실제 거래가는 달라질 수 있습니다.</div>'+outlookNote(gu);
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
  const stats=outlookChoice(gu,months)??D.meta.complexOutlook?.periods[months].validation??periodFor(months).districts[gu],spread=stats.error80/100;
  const rangeLabel=correctionFor(id,months)?.applied===true?'보정 전 모형의 과거 오차를 적용한 참고 범위':'과거 오차를 반영한 참고 범위';
  body=complexDetails(id,base,months)+
   '<div class="forecastBand"><small>'+rangeLabel+'</small><b>'+money(value*(1-spread))+' ~ '+money(value*(1+spread))+'원</b></div>';
 }
 if(!trial&&D.meta.outlook){
  body+=forecastSteps(id,base,months,context)+
   '<div class="forecastCaption">예측 기간이 길수록 불확실성이 큽니다. 실제 거래가는 참고 범위를 벗어날 수 있습니다.</div>'+
   outlookNote(gu);
 }
 body+=future?'<details class="outlookNote"><summary>현재 추정가 구성'+icon('right')+'</summary>'+detail+'</details>':detail;
 return '<div class="box forecastBox"><small>'+stamp+' · '+title+'</small><strong class="hero blue">'+money(value)+'원</strong>'+unit+body+'</div>';
}
