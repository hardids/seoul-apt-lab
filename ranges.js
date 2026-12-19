'use strict';

// Empty bounds are genuinely open. Years use the published data date, including on past-price maps.
const rangeNames={area:'전용면적',budget:'예산',households:'세대수',year:'준공연도',subway:'역세권'};
const rangeUnits={area:'㎡',budget:'억',households:'세대',year:'년',subway:'m'};
const rangeFilters={area:null,budget:null,households:null,year:null,subway:null};
function makeRange(low=null,high=null,exclusive=false){
 return low==null&&high==null?null:{low,high,exclusive:exclusive&&high!=null};
}
function inRange(value,rule){
 if(!rule)return true;
 return Number.isFinite(value)&&(rule.low==null||value>=rule.low)&&
  (rule.high==null||(rule.exclusive?value<rule.high:value<=rule.high));
}
function baseYear(){return Math.floor(Number(D.meta.last)/10000)}
function builtYear(id){
 const year=A[id][4];
 return Number.isInteger(year)&&year>=1800&&year<=baseYear()?year:null;
}
function complexMatches(id,filters=rangeFilters){
 return (!filters.households||inRange(individualHouseholds(id),filters.households))&&
  (!filters.year||inRange(builtYear(id),filters.year))&&
  (!filters.subway||inRange(subwayMeters(id),filters.subway));
}
function matchesUnit(area,price,filters=rangeFilters){
 return inRange(area,filters.area)&&inRange(price/10000,filters.budget);
}
function matchesTransaction(row,filters=rangeFilters){
 return complexMatches(row[0],filters)&&matchesUnit(row[2],row[model],filters);
}
// Both limits must match the same sale or estimate, even for multi-size complexes.
function visitMatches(filters,visit,gu=''){
 if(model===6){
  for(const [key,rows] of Object.entries(E)){
   const id=+key;
   if((gu&&A[id][0]!==gu)||!complexMatches(id,filters))continue;
   for(const row of rows){
    const price=selectedPrice(row,id);
    if(matchesUnit(row[0],price,filters))visit(id,row,row[0],price/10000);
   }
  }
 }else{
  const period=+$('period').value;
  for(const row of activeRows()){
   if((gu&&A[row[0]][0]!==gu)||(period&&Math.floor(row[1]/100)!==period))continue;
   if(matchesTransaction(row,filters))visit(row[0],row,row[2],row[model]/10000);
  }
 }
}
function resetRanges(forId=null){
 let removed=[];
 for(const key of Object.keys(rangeFilters)){
  if(!rangeFilters[key])continue;
  if(forId!=null&&['year','households','subway'].includes(key)){
   if(complexMatches(forId,{[key]:rangeFilters[key]}))continue;
   removed.push(rangeNames[key]);
  }
  rangeFilters[key]=null;
 }
 if(removed.length)toast('선택한 단지를 표시하기 위해 '+removed.join('·')+' 조건을 해제했습니다.');
}
function yearShortcuts(year){
 return [['5년 이내 신축',makeRange(year-5)],['10년 이내 준신축',makeRange(year-10)],['30년 이상 구축',makeRange(null,year-30)]];
}
function shortcuts(key){
 if(key==='year')return yearShortcuts(baseYear());
 if(key==='subway')return [300,500,700,1000,1500,2000].map(v=>[subwayLimit(v),makeRange(null,v)]);
 if(key==='area')return [['40㎡ 미만',makeRange(null,40,true)],['40~60㎡ 미만',makeRange(40,60,true)],
  ['60~85㎡ 미만',makeRange(60,85,true)],['85~102㎡ 미만',makeRange(85,102,true)],['102㎡ 이상',makeRange(102)]];
 if(key==='budget')return [5,7,10,12,15,20,30].map(v=>[v+'억 이하',makeRange(null,v)]);
 return [100,300,500,1000,1500,2000,3000,5000].map(v=>[num(v)+'세대 이상',makeRange(v)]);
}
const sameRange=(a,b)=>a?.low===b?.low&&a?.high===b?.high&&a?.exclusive===b?.exclusive;
function rangeText(key,r,short=false){
 if(!r)return rangeNames[key]+' 전체';
 const unit=rangeUnits[key],fmt=v=>key==='households'&&!(short&&r.low!=null&&r.high!=null)?num(v):String(v);
 const {low,high,exclusive}=r;
 if(key==='subway'&&low==null)return subwayLimit(high);
 if(short&&key==='year'){
  const entry=yearShortcuts(baseYear()).find(([,v])=>sameRange(r,v));
  if(entry)return entry[0].split(' ').slice(0,2).join(' ');
 }
 if(low==null)return fmt(high)+unit+(key==='year'?' 이전':exclusive?' 미만':' 이하');
 if(high==null)return fmt(low)+unit+(key==='year'?' 이후':' 이상');
 if(low===high)return fmt(low)+unit;
 return fmt(low)+'~'+fmt(high)+unit+(exclusive?' 미만':'');
}
function rangeSummary(){
 return Object.keys(rangeNames).filter(k=>rangeFilters[k]).map(k=>(k==='subway'?'역까지 ':'')+rangeText(k,rangeFilters[k])).join(' · ');
}
function renderRangeButtons(){
 for(const [key,name] of Object.entries(rangeNames)){
  const rule=rangeFilters[key],button=$(key);
  const label=rule?rangeText(key,rule,true):name;
  button.classList.toggle('active',!!rule);
  button.querySelector('span').textContent=label;
  button.title=rule?name+' '+rangeText(key,rule):name+' 범위 설정';
  button.setAttribute('aria-label',button.title);
 }
}

// One value set per complex keeps repeat sales from inflating a bar or the live result count.
function rangePopulation(key){
 const groups=new Map(),filters={...rangeFilters,[key]:null};
 visitMatches(filters,(id,row,area,price)=>{
  let values=groups.get(id);
  if(!values){
   groups.set(id,values=[]);
   if(key==='year')values.push(builtYear(id));
   if(key==='households')values.push(individualHouseholds(id));
   if(key==='subway')values.push(subwayMeters(id));
  }
  if(key==='area')values.push(area);
  if(key==='budget')values.push(price);
 },$('gu').value);
 return Array.from(groups.values());
}
function countRange(groups,rule){
 if(!rule)return groups.length;
 let n=0;
 for(const values of groups)if(values.some(v=>inRange(v,rule)))n++;
 return n;
}
function rangeScale(key,groups){
 let top=0,bottom=baseYear()-60;
 for(const values of groups)for(const value of values)if(Number.isFinite(value)){
  top=Math.max(top,value);bottom=Math.min(bottom,value);
 }
 // Keep the entire price and household tails accessible while giving common thresholds more space.
 const last=(min,unit)=>Math.max(min,Math.ceil(top/unit)*unit);
 if(key==='budget')return {ticks:[0,5,10,20,30,50,last(300,50)],step:0.1,decimals:2};
 if(key==='households')return {ticks:[0,500,1000,2000,5000,last(15000,1000)],step:10,decimals:0};
 if(key==='subway')return {ticks:[0,250,500,1000,2000,last(5000,1000)],step:1,decimals:0};
 if(key==='area'){
  const max=last(300,60);
  return {ticks:Array.from({length:6},(_,i)=>max*i/5),step:1,decimals:4};
 }
 const start=Math.floor(bottom/10)*10,end=baseYear();
 return {ticks:[start,end],step:1,decimals:0};
}
function scalePosition(ticks,value){
 const n=ticks.length-1;
 if(value<=ticks[0])return 0;
 for(let i=0;i<n;i++)if(value<=ticks[i+1])return (i+(value-ticks[i])/(ticks[i+1]-ticks[i]))/n;
 return 1;
}
function scaleValue(scale,p){
 const t=scale.ticks,n=t.length-1,part=Math.max(0,Math.min(1,p))*n,i=Math.min(n-1,Math.floor(part));
 const value=t[i]+(t[i+1]-t[i])*(part-i);
 return +(Math.round(value/scale.step)*scale.step).toFixed(scale.decimals);
}
function histogram(groups,scale,key){
 const n=key==='year'?scale.ticks[1]-scale.ticks[0]+1:(scale.ticks.length-1)*10;
 const counts=Array(n).fill(0);
 for(const values of groups){
  const seen=new Set();
  for(const v of values)if(Number.isFinite(v)){
   const index=key==='year'?v-scale.ticks[0]:Math.min(n-1,Math.floor(scalePosition(scale.ticks,v)*n+1e-10));
   if(!seen.has(index)){seen.add(index);counts[index]++}
  }
 }
 return counts;
}

function refreshScope(){
 clearSearch();render();
 focusFilteredResults();
}
function initRangeFilters(){
 const dialog=$('rangeDialog'),form=$('rangeForm'),plot=$('rangePlot');
 const fields=[$('rangeLow'),$('rangeHigh')],thumbs=[$('thumbLow'),$('thumbHigh')];
 let key,groups,scale,presets,bars,counts,rule,error,caption,drag=null;
 const ends=()=>[rule?.low??scale.ticks[0],rule?.high??scale.ticks.at(-1)];
 const percentage=v=>scalePosition(scale.ticks,v)*100;
 function labels(){
  const unit=rangeUnits[key],year=key==='year';
  $('rangeTitle').textContent=rangeNames[key];
  $('rangePresets').className='presets-'+key;
  caption=($('gu').value||'서울 전체')+' 단지 분포';
  $('rangeRegion').textContent=caption;
  $('rangeCaption').textContent={
   area:'전용면적을 ㎡ 단위로 선택하세요.',
   budget:modeName()+' 기준으로 가격 범위를 선택하세요.',
   households:'개별 단지의 총세대수를 기준으로 합니다.',
   subway:'단지 대표 위치에서 가장 가까운 지하철역까지의 직선거리입니다.',
   year:'연식은 '+baseYear()+'년에서 준공연도를 빼서 계산합니다.'
  }[key];
  $('lowName').textContent=year?'시작 연도':'최소';
  $('highName').textContent=year?'종료 연도':'최대';
  fields.forEach((field,i)=>{
   const label=rangeNames[key]+(i?' 최댓값':' 최솟값');
   field.setAttribute('aria-label',label+' ('+unit+')');
   field.nextElementSibling.textContent=unit;
   field.min=scale.ticks[0];field.max=scale.ticks.at(-1);
   field.step=String(1/10**scale.decimals);
   field.inputMode=scale.decimals?'decimal':'numeric';
   thumbs[i].setAttribute('aria-label',label+' 조절');
  });
  const [start,end]=[scale.ticks[0],scale.ticks.at(-1)];
  const ticks=year?[start,...[end-45,end-30,end-15].filter(v=>v>start+8),end]:scale.ticks;
  $('rangeTicks').innerHTML=ticks.map((t,i)=>'<span style="left:'+percentage(t)+'%">'+
   (year?String(t):num(t))+(i===ticks.length-1&&key!=='households'?unit:'')+'</span>').join('');
 }
 function validate(){
  for(const field of fields){
   if(field.validity.badInput)return '숫자를 입력해 주세요.';
   if(field.value==='')continue;
   if(field.validity.rangeUnderflow||field.validity.rangeOverflow)return field.min+'~'+field.max+rangeUnits[key]+' 범위에서 입력해 주세요.';
   if(field.validity.stepMismatch)return scale.decimals?'소수점 아래 '+scale.decimals+'자리까지 입력할 수 있습니다.':'정수로 입력해 주세요.';
  }
  if(rule?.low!=null&&rule?.high!=null&&rule.low>rule.high)return '최솟값을 최댓값 이하로 입력해 주세요.';
  return '';
 }
 function update(sync=true){
  if(sync){
   fields[0].value=rule?.low??'';
   fields[1].value=rule?.high??'';
  }
  error=validate();
  const [low,high]=ends(),from=percentage(low),to=percentage(high);
  const note={
   area:rule?.exclusive?'선택한 구간의 끝값은 제외됩니다. 숫자를 직접 입력하면 양끝값을 포함합니다.':'직접 입력한 양끝값을 포함합니다. 한 단지가 여러 면적 구간에 집계될 수 있습니다.',
   budget:'1억은 10,000만원입니다. 가격대별로 눈금 간격이 다르며 한 단지가 여러 구간에 포함될 수 있습니다.',
   households:'구간마다 눈금 간격이 다릅니다. 범위를 정하면 통합 집계와 세대수 미확인 단지는 제외됩니다.',
   subway:'서울시 역사 좌표 기준으로 1m 단위로 올림합니다. 출입구까지의 도보 거리와 다르며, 거리 미확인 단지는 조건 적용 시 제외됩니다.',
   year:'시작과 종료 연도를 모두 포함합니다. 한쪽을 비워 두면 해당 방향으로 제한이 없습니다.'
  }[key];
  const n=error?0:countRange(groups,rule);
  $('rangeHint').textContent=error||(!n?'조건에 맞는 단지가 없습니다. 범위를 넓히거나 다른 필터를 조정해 보세요.':note);
  $('rangeHint').classList.toggle('invalid',!!error||!n);
  $('rangeSummary').textContent=error?'범위 확인':rangeText(key,rule);
  $('rangeApply').disabled=!!error;
  $('rangeApply').textContent=error?'범위를 확인하세요':n?num(n)+'개 단지 보기':'0개 단지 · 적용';
  $('rangeFill').style.left=from+'%';
  $('rangeFill').style.width=Math.max(0,to-from)+'%';
  thumbs.forEach((thumb,i)=>{
   const val=i?high:low;
   thumb.style.left=(i?to:from)+'%';
   thumb.setAttribute('aria-valuemin',i?low:scale.ticks[0]);
   thumb.setAttribute('aria-valuemax',i?scale.ticks.at(-1):high);
   thumb.setAttribute('aria-valuenow',val);
   thumb.setAttribute('aria-valuetext',(i?rule?.high:rule?.low)==null?'제한 없음':val+rangeUnits[key]);
  });
  for(let i=0;i<bars.length;i++){
   const inside=key==='year'?inRange(scale.ticks[0]+i,rule):
    (rule?.exclusive?i*100<to*bars.length:i*100<=to*bars.length)&&(i+1)*100>from*bars.length;
   bars[i].classList.toggle('inRange',!error&&inside);
  }
  for(const b of $('rangePresets').children)b.setAttribute('aria-pressed',sameRange(rule,presets[b.value][1]));
 }
 function moveThumb(i,value){
  const [low,high]=ends(),start=scale.ticks[0],end=scale.ticks.at(-1);
  value=Math.min(end,Math.max(start,+value.toFixed(scale.decimals)));
  rule=i?makeRange(rule?.low,value>=end?null:Math.max(low,value)):
   makeRange(value<=start?null:Math.min(high,value),rule?.high);
  update();
 }
 function pointerValue(e){
  const rect=plot.getBoundingClientRect();
  return scaleValue(scale,(e.clientX-rect.left)/rect.width);
 }
 function inspectBar(e){
  const index=Array.prototype.indexOf.call(bars,e.target);
  if(index<0){$('rangeRegion').textContent=caption;return}
  const first=scale.ticks[0];
  let text=(first+index)+'년';
  if(key!=='year'){
   const lo=scaleValue(scale,index/bars.length),hi=scaleValue(scale,(index+1)/bars.length);
   text=key==='households'||key==='subway'?num(lo)+'~'+num(index===bars.length-1?hi:hi-1)+rangeUnits[key]:
    lo+'~'+hi+rangeUnits[key]+(index===bars.length-1?'':' 미만');
  }
  $('rangeRegion').textContent=text+' · '+num(counts[index])+'곳';
 }
 plot.onpointerdown=e=>{
  if(!e.isPrimary||e.button!==0)return;
  $('rangeRegion').textContent=caption;
  e.preventDefault();
  const [lo,hi]=ends(),v=pointerValue(e),rect=plot.getBoundingClientRect(),p=100*(e.clientX-rect.left)/rect.width;
  let i=thumbs.indexOf(e.target);
  if(i<0||(percentage(hi)-percentage(lo))*rect.width/100<41)i=p<(percentage(lo)+percentage(hi))/2?0:1;
  drag={id:e.pointerId,index:i};
  plot.setPointerCapture(e.pointerId);
  thumbs[i].focus({preventScroll:true});
  if(!thumbs.includes(e.target))moveThumb(i,v);
 };
 plot.onpointermove=e=>{
  if(!drag){inspectBar(e);return}
  if(drag.id!==e.pointerId)return;
  if(ends()[0]===ends()[1])drag.index=pointerValue(e)<ends()[0]?0:1;
  moveThumb(drag.index,pointerValue(e));
 };
 plot.onpointerleave=()=>{$('rangeRegion').textContent=caption};
 plot.onlostpointercapture=()=>{drag=null};
 thumbs.forEach((thumb,i)=>thumb.onkeydown=e=>{
  const v=ends()[i],step=scale.step;
  const next={ArrowRight:v+step,ArrowUp:v+step,ArrowLeft:v-step,ArrowDown:v-step,
   PageUp:v+step*10,PageDown:v-step*10,Home:scale.ticks[0],End:scale.ticks.at(-1)}[e.key];
  if(next==null)return;
  e.preventDefault();moveThumb(i,next);
 });
 for(const field of fields)field.oninput=()=>{
  rule=makeRange(...fields.map(f=>f.value===''?null:f.valueAsNumber));update(false);
 };
 $('rangePresets').onclick=e=>{
  const button=e.target.closest('button');
  if(!button)return;
  rule=presets[button.value][1];update();
 };
 $('rangeClear').onclick=()=>{rule=null;update()};
 $('rangeClose').onclick=()=>dialog.close();
 dialog.onclick=e=>{
  if(e.target!==dialog)return;
  const r=dialog.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();
 };
 dialog.onclose=()=>{$(key).setAttribute('aria-expanded','false');drag=null};
 form.onsubmit=e=>{
  e.preventDefault();
  if(error)return;
  rangeFilters[key]=rule;
  dialog.close();refreshScope();
 };
 for(const name of Object.keys(rangeFilters)){
  $(name).setAttribute('aria-expanded','false');
  $(name).onclick=()=>{
   key=name;rule=rangeFilters[key];
   groups=rangePopulation(key);scale=rangeScale(key,groups);presets=shortcuts(key);
   labels();
   $('rangePresets').innerHTML=presets.map(([label],i)=>'<button type="button" value="'+i+'">'+label+'</button>').join('');
   counts=histogram(groups,scale,key);
   const highest=Math.max(1,...counts);
   $('rangeBars').innerHTML=counts.map(n=>'<i style="height:'+(n?Math.max(2,n/highest*100):0)+'%"></i>').join('');
   bars=$('rangeBars').children;
   update();
   const rect=$(key).getBoundingClientRect();
   dialog.style.setProperty('--center',(rect.left+rect.width/2)+'px');
   dialog.style.setProperty('--top',Math.max(10,rect.bottom+10)+'px');
   $(key).setAttribute('aria-expanded','true');
   dialog.showModal();dialog.scrollTop=0;
  };
 }
}
