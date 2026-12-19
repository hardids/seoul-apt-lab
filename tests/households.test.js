'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const ctx=vm.createContext({document:{querySelectorAll:()=>[]}});
const run=s=>vm.runInContext(s,ctx);
run(fs.readFileSync('map.js','utf8'));
run(fs.readFileSync('households.js','utf8'));
run(fs.readFileSync('subway.js','utf8'));
const app=fs.readFileSync('app.js','utf8');
run(app.slice(0,app.lastIndexOf('init().catch(')));
run("A=[['송파구','가락동','헬리오시티','913',2018],['성북구','장위동','장위자이레디언트(1단지)','62-1',2025]]");

test('search, transaction lists and detail show the same count',()=>{
  run("D={households:{0:[9510,'11710120384641']}}; model=4;values.set(0,200000); ranked=[[0,[[0,0,0,0,200000]]]]");
  for(const expression of ['item(0)','item(0,"calc")','unitRow(0)','listRows()','householdFacts(0)'])
    assert.match(run(expression),/9,510세대/);
  assert.match(run('householdFacts(0)'),/11710120384641/);
  assert.match(run('householdFacts(0)'),/data\.go\.kr\/data\/15106861/);
});
test('combined figures stay labelled and external text is escaped',()=>{
  run("D={households:{1:[2840,'<출처>','https://example.org/?q=1&b=2','통합','<전체>']}}");
  assert.match(run('item(1)'),/통합 2,840세대/);
  const s=run('householdFacts(1)');
  assert.match(s,/통합 2,840세대/);
  assert.match(s,/&lt;출처&gt;/);
  assert.match(s,/&lt;전체&gt;/);
  assert.match(s,/q=1&amp;b=2/);
});
test('missing or zero counts never become 0 households',()=>{
  for(const value of ['{}','{households:{0:[0]}}','{households:{0:["0"]}}']){
    run('D='+value);
    assert.equal(run('householdText(0)'),'세대수 미확인');
    assert.match(run('householdFacts(0)'),/2018년 준공/);
  }
});

function filterFixture(){
  const fields=['gu','area','budget','period','households','year','subway','side','query','matches','clear'];
  const controls=Object.fromEntries(fields.map(k=>[k,{value:'',options:[],dataset:{},setAttribute(){},
    classList:{toggle(){}},querySelector(){return {}},
    parentNode:{classList:{toggle(){}}}}]));
  const c=vm.createContext({document:{querySelectorAll:()=>[],getElementById:k=>controls[k]}});
  const exec=s=>vm.runInContext(s,c);
  for(const file of ['map.js','market.js','households.js','subway.js','unit-types.js','outlook.js','ranges.js'])exec(fs.readFileSync(file,'utf8'));
  exec(app.slice(0,app.lastIndexOf('init().catch(')));
  exec(`
    map={getZoom:()=>null};side=()=>{};overview=()=>{};
    order=[0,1,2,3,4,5,6];
    A=order.map(i=>[i===1?'중구':'송파구','가락동','단지'+i,'1',2018]);
    terms=A.map(a=>a[2]);
    H=order.map(i=>[i,i===3?260201:260101,i===2?59:84,4,70000,80000]);
    D={meta:{last:'20261219'},live:H,households:{
      0:[499],1:[500],2:[999],3:[1000],4:[2840,'','','통합'],5:[0]}};
    E=Object.fromEntries(H.map(([i,date,area])=>[i,[[area,1,1,70000,date,80000,0,0,0,90000]]]));
    liveGroups=histGroups=by(H,r=>r[0]);
  `);
  return {controls,exec,limit:n=>exec('rangeFilters.households=makeRange('+(n||'null')+')')};
}

test('map and list use inclusive minimums in all price modes and omit uncertain counts',()=>{
  const {limit,exec}=filterFixture();
  for(const mode of [6,7,4,5]){
    for(const [minimum,want] of [['',[0,1,2,3,4,5,6]],['500',[1,2,3]],['1000',[3]],['2000',[]]]){
      limit(minimum);
      exec('setMode('+mode+')');
      assert.deepEqual(Array.from(exec('[...values.keys()]')),want);
      assert.deepEqual(Array.from(exec('ranked.map(r=>r[0])')),want);
    }
  }
});

test('households combine with district, area, price and transaction month',()=>{
  const {controls,exec}=filterFixture();
  controls.gu.value='송파구';
  exec('rangeFilters.households=makeRange(500);rangeFilters.area=makeRange(60,85,true);rangeFilters.budget=makeRange(null,8)');
  assert.equal(exec('setMode(6);ranked.map(r=>r[0]).join()'),'3');
  assert.equal(exec('setMode(7);values.size'),0);
  exec('rangeFilters.budget=makeRange(null,7)');
  assert.equal(exec('setMode(4);ranked.map(r=>r[0]).join()'),'3');
  controls.period.value='2601';
  assert.equal(exec('render();ranked.length'),0);
  controls.period.value='2602';
  assert.equal(exec('render();ranked.map(r=>r[0]).join()'),'3');
});

test('search and selected complex follow the minimum and reset restores the full map',()=>{
  const {controls,exec}=filterFixture();
  controls.query.value='단지';
  exec('rangeFilters.households=makeRange(1000);apt=1;render();query()');
  assert.equal(exec('apt'),null);
  assert.match(controls.matches.innerHTML,/단지3/);
  assert.doesNotMatch(controls.matches.innerHTML,/단지[012456]/);
  exec('clearFilters(3)');
  assert.equal(exec('rangeFilters.households.low'),1000);
  exec('reset()');
  assert.equal(exec('rangeFilters.households'),null);
  assert.equal(controls.period.value,'');
  assert.equal(exec('model'),4);
  assert.equal(exec('values.size'),7);
});

test('nearby pin groups and the visible list only offer qualifying complexes',()=>{
  const {controls,exec,limit}=filterFixture();
  limit(500);
  controls.street={classList:{toggle(){}}};
  controls.status={};controls.visibleList={};
  controls.mapUnits={insertAdjacentHTML(){}};controls.nextUnits={};
  exec(`
    D.coords=order.map(()=>[37.5,127]);
    map={getZoom:()=>15,getBounds:()=>({contains:()=>true}),getSize:()=>({x:375}),
      latLngToContainerPoint:()=>({x:100,y:100})};
    let marker='',caption='';
    pins={clearLayers(){marker=''}};outline={clearLayers(){}};
    pin=(point,html)=>{marker+=html};
    modal=(title,text)=>{caption=text};
    setMode(4);showUnits(visible,'지도 안의 단지');
  `);
  assert.match(exec('marker'),/data-pack="1,2,3"/);
  assert.match(exec('caption'),/500세대 이상/);
  assert.equal(controls.visibleList.textContent,'이 지역 단지 3곳 보기');
  limit(1000);
  exec('render()');
  assert.match(exec('marker'),/data-pin="3"/);
  assert.doesNotMatch(exec('marker'),/data-pack/);
  limit(2000);
  exec('render()');
  assert.equal(exec('marker'),'');
  assert.equal(controls.visibleList.disabled,true);
});

test('the published year sets the 5, 10 and 30 year boundaries on all four maps',()=>{
  const {exec}=filterFixture();
  exec('A.forEach((a,i)=>a[4]=[2021,2016,1996,1997,2026,0,2027][i])');
  for(const mode of [6,7,4,5]){
    exec('setMode('+mode+')');
    for(const [idx,expected] of [[0,[0,4]],[1,[0,1,4]],[2,[2]]]){
      exec('rangeFilters.year=shortcuts("year")['+idx+'][1];render()');
      assert.deepEqual(Array.from(exec('[...values.keys()]')),expected);
      assert.equal(exec('countRange(rangePopulation("year"),rangeFilters.year)'),expected.length);
    }
  }
  exec('D.meta.last=20270102;rangeFilters.year=shortcuts("year")[0][1];render()');
  assert.deepEqual(Array.from(exec('[...values.keys()]')),[4,6]);
  assert.equal(exec('reset();values.size'),7);
});

test('custom numeric bounds are inclusive, and price and area must match the same row',()=>{
  const {exec}=filterFixture();
  exec('setMode(6);E[1].push([59.88,1,5,80000,260201,123400]);rangeFilters.year=makeRange(2018,2018);'+
       'rangeFilters.households=makeRange(500,999);rangeFilters.area=makeRange(59.88,59.88);'+
       'rangeFilters.budget=makeRange(7.5,8);render()');
  assert.equal(exec('values.size'),0);
  assert.equal(exec('rangeFilters.budget=makeRange(12.34,12.34);render();values.get(1)'),123400);
  assert.equal(exec('inRange(85,shortcuts("area")[2][1])'),false);
  assert.equal(exec('inRange(85,makeRange(60,85))'),true);
  exec('reset();rangeFilters.households=makeRange(null,500);render()');
  assert.deepEqual(Array.from(exec('[...values.keys()]')),[0,1]);
});

test('bar counts ignore repeat sales and the open filter, but honor other filters and region',()=>{
  const {controls,exec}=filterFixture();
  controls.gu.value='송파구';
  exec('D.live.push(...D.live);rangeFilters.households=makeRange(500);rangeFilters.year=makeRange(2000,2010);setMode(4)');
  assert.equal(exec('values.size'),0);
  assert.equal(exec('const pool=rangePopulation("year");countRange(pool,null)'),2);
  assert.equal(exec('histogram(pool,rangeScale("year",pool),"year").reduce((a,b)=>a+b)'),2);
  assert.equal(exec('rangePopulation("area").length'),0);
  exec('rangeFilters.year=null');
  assert.equal(exec('const areas=rangePopulation("area");histogram(areas,rangeScale("area",areas),"area").reduce((a,b)=>a+b)'),2);
});

test('slider ticks round trip through the price and size scales including the tail',()=>{
  const {exec}=filterFixture();
  for(const k of ['area','budget','year','households','subway']){
    assert.equal(exec('(()=>{const s=rangeScale("'+k+'",[]);return s.ticks.every(t=>scaleValue(s,scalePosition(s.ticks,t))===t)})()'),true);
  }
});

test('reframe an empty viewport only for matching, located units in the chosen district',()=>{
  const {exec,controls}=filterFixture();
  controls.gu.value='중구';
  exec(`
    D.coords=order.map(i=>[37.5,127+i/100]);
    rangeFilters.households=makeRange(500);render();
    let refits=[];map={getZoom:()=>14,fitBounds:points=>refits.push(points)};paint=()=>{};
    focusFilteredResults();
  `);
  assert.equal(exec('refits.length'),1);
  assert.equal(exec('refits[0].length'),1);
  assert.equal(exec('refits[0][0]===D.coords[1]'),true);
  exec('visible=[1];focusFilteredResults();visible=[];values.clear();focusFilteredResults()');
  assert.equal(exec('refits.length'),1);
});

test('nearest station and straight-line meters are escaped and stay consistent across views',()=>{
  run("D={subway:{stations:{'0320':['을지로3가역','3호선',37.5,127]},nearest:[['0320',180]]}};model=4");
  for(const view of ['item(0)','unitRow(0)','listRows()','subwayFacts(0,true)']){
    assert.match(run(view),/을지로3가역/);
    assert.match(run(view),/직선 180m/);
  }
  assert.match(run('subwayFacts(0,true)'),/역 위치 보기/);
  assert.doesNotMatch(run('subwayFacts(0)'),/역 위치 보기/);
  run("D.subway.stations['0320'][0]='<역명>';D.subway.nearest[0][1]=0");
  assert.match(run('subwayRow(0)'),/&lt;역명&gt; · 직선 0m/);
  assert.equal(run('subwayMeters(1)'),null);
  for(const input of ['["unknown",0]','["0320",-1]','["0320","350"]','["0320",null]']){
    assert.equal(run('D.subway.nearest[0]='+input+';subwayMeters(0)'),null);
  }
});

test('every price mode includes exact 500m and 1km limits, excludes unknowns and resets',()=>{
  const {exec,controls}=filterFixture();
  exec("D.subway={stations:{a:['역명','3호선',37.5,127]},nearest:[499,500,501,999,1000,1001].map(n=>['a',n])}");
  for(const mode of [6,7,4,5]){
    exec('resetRanges();setMode('+mode+')');
    for(const [label,expected] of [['500m 이내',[0,1]],['1km 이내',[0,1,2,3,4]]]){
      exec('rangeFilters.subway=shortcuts("subway").find(x=>x[0]==="'+label+'")[1];render()');
      assert.deepEqual(Array.from(exec('[...values.keys()]')),expected);
      assert.equal(exec('countRange(rangePopulation("subway"),rangeFilters.subway)'),expected.length);
      assert.equal(exec('rangeSummary()'),'역까지 '+label);
    }
    exec('rangeFilters.subway=makeRange(500,999);rangeFilters.households=makeRange(500);render()');
    assert.deepEqual(Array.from(exec('[...values.keys()]')),[1,2,3]);
    controls.gu.value='송파구';
    assert.equal(exec('countRange(rangePopulation("subway"),rangeFilters.subway)'),2);
    assert.equal(exec('reset();values.size'),7);
  }
});

test('distance filter also limits search and clears an excluded selected apartment',()=>{
  const {exec,controls}=filterFixture();
  controls.query.value='단지';
  exec("D.subway={stations:{a:['역','노선',37.5,127]},nearest:[['a',500],['a',501]]};"+
       "rangeFilters.subway=makeRange(null,500);apt=1;render();query()");
  assert.equal(exec('apt'),null);
  assert.match(controls.matches.innerHTML,/단지0/);
  assert.doesNotMatch(controls.matches.innerHTML,/단지[1-6]/);
  assert.equal(exec("resetRanges(0);rangeFilters.subway.high"),500);
  assert.equal(exec("toast=()=>{};resetRanges(1);rangeFilters.subway"),null);
});

function forecastFixture(){
 const {controls,exec}=filterFixture();
 const links=[0,3,12,24].map(months=>({dataset:{months:String(months)},setAttribute(k,v){this[k]=v}}));
 controls.horizons={querySelectorAll:()=>links};
 controls.forecastSwitch={};
 exec("D.unitTypes={byApt:{},sources:{}};D.meta.outlook={scale:1000000,periods:{}};"+
      "for(const [months,target,factor] of [[3,20270319,1050000],[12,20271219,1100000],[24,20281219,900000]])"+
      "D.meta.outlook.periods[months]={target,districts:{'중구':{factor:950000},'송파구':{factor}}};"+
      "initOutlook();render()");
 return {controls,exec,links};
}

test('default, reset and switch-off use actual prices while the checkbox opens three months ahead',()=>{
 const {controls,exec,links}=forecastFixture(),toggle=controls.forecastSwitch;
 assert.equal(exec('model'),4);
 assert.equal(exec('values.get(0)'),70000);
 assert.equal(toggle.checked,false);
 assert.equal(controls.horizons.hidden,true);
 controls.period.value='2601';
 toggle.checked=true;toggle.onchange();
 assert.equal(exec('values.get(0)'),84000);
 assert.equal(exec('values.get(1)'),76000);
 assert.equal(exec('modeName()'),'3개월 뒤 예측가');
 assert.equal(controls.horizons.hidden,false);
 assert.equal(links[1]['aria-pressed'],true);
 toggle.checked=false;toggle.onchange();
 assert.equal(exec('values.get(0)'),70000);
 assert.equal(controls.period.value,'2601');
 assert.equal(exec('values.has(3)'),false);
 exec('setMode(6,24);reset()');
 assert.equal(exec('model'),4);
 assert.equal(controls.period.value,'');
 assert.equal(controls.forecastSwitch.checked,false);
 assert.equal(exec('values.size'),7);
});

test('timeline, filtered rows, price pins, budgets and histogram use the selected forecast',()=>{
 const {controls,exec,links}=forecastFixture();
 exec('rangeFilters.households=makeRange(500);rangeFilters.budget=makeRange(null,8.5)');
 for(const [i,price,count] of [[0,80000,3],[1,84000,3],[2,88000,1],[3,72000,3]]){
  links[i].onclick();
  assert.equal(exec('projectedPrice(0,80000,currentHorizon())'),price);
  assert.equal(exec('values.size'),count);
  assert.equal(exec('ranked.length'),count);
  assert.equal(exec('countRange(rangePopulation("budget"),rangeFilters.budget)'),count);
  assert.equal(exec('E[0][0][5]'),80000);
  assert.equal(exec('values.get(1)'),i?76000:80000);
  assert.equal(controls.forecastSwitch.checked,true);
 }
 assert.match(exec('unitRow(2)'),/7.2억/);
 assert.match(exec('forecastSteps(2,80000,24,"calcstep")'),/7억 2,000만원/);
 assert.equal(exec('projectedPrice(0,100005,24)'),90005);
 exec('rangeFilters.budget=null;setMode(7)');
 assert.equal(exec('values.get(1)'),90000);
 assert.equal(exec('currentHorizon()'),0);
 assert.equal(controls.forecastSwitch.checked,false);
 assert.equal(exec('setMode(5);values.get(1)'),80000);
 assert.equal(exec('setMode(6);values.get(1)'),80000);
});

test('changing the horizon explains a switch of representative size under a price cap',()=>{
 const {exec}=forecastFixture();
 exec("let message='';toast=text=>message=text;"+
  "E[0].push([59,1,1,71000,260101,70000,0,0,0,73000]);E[0][0][2]=2;"+
  "rangeFilters.budget=makeRange(null,8.5);apt=0;setMode(6,3)");
 assert.equal(exec('chosen.get(0)[0]'),84);
 assert.equal(exec('setMode(6,12);chosen.get(0)[0]'),59);
 assert.match(exec('message'),/대표 면적/);
 exec('rangeFilters.area=makeRange(80);setMode(6,12)');
 assert.equal(exec('apt'),null);
 assert.match(exec('message'),/조회 조건/);
});

test('two complexes in one district use distinct factors in map, budgets, steps and calculator',()=>{
 const {exec}=forecastFixture();
 exec("D.meta.complexOutlook={trendThrough:20261120};"+
  "D.complexOutlook={0:{pairs:2,years:1,trend:3.2,sales:6,factors:{3:1080000,12:1120000,24:930000},effects:{3:[4000,8000,10000,6000,2000]}},"+
  "2:{pairs:0,years:0,trend:null,sales:1,factors:{3:1020000,12:1080000,24:910000},effects:{3:[0,-8000,-10000,-10000,-2000]}}};setMode(6,3)");
 assert.equal(exec('values.get(0)'),86400);
 assert.equal(exec('values.get(2)'),81600);
 assert.equal(exec('values.get(3)'),84000);
 assert.match(exec('unitRow(0)'),/8.6억/);
 assert.match(exec('forecastSteps(0,80000,12,"calcstep")'),/8억 9,600만원/);
 assert.match(exec('complexDetails(0,80000,3)'),/전년 대비 \+3.20%/);
 assert.match(exec('complexDetails(0,80000,3)'),/송파구 기준 <b>\+5.00%/);
 assert.match(exec('complexDetails(2,80000,3)'),/실거래 추이는 반영하지/);
 exec('rangeFilters.budget=makeRange(null,8.3);render()');
 assert.equal(exec('values.has(0)'),false);
 assert.equal(exec('values.has(2)'),true);
 assert.equal(exec('countRange(rangePopulation("budget"),rangeFilters.budget)'),2);
 exec('setMode(6,0)');
 assert.equal(exec('values.get(0)'),80000);
 assert.equal(exec('values.get(2)'),80000);
 exec('setMode(4)');
 assert.equal(exec('values.get(0)'),70000);
});
