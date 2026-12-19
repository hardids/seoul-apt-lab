'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const ctx=vm.createContext({document:{querySelectorAll:()=>[]}});
const run=s=>vm.runInContext(s,ctx);
run(fs.readFileSync('map.js','utf8'));
run(fs.readFileSync('households.js','utf8'));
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
  const fields=['gu','area','budget','period','minHouseholds','side','query','matches','clear'];
  const controls=Object.fromEntries(fields.map(k=>[k,{value:'',options:[],dataset:{},setAttribute(){},
    parentNode:{classList:{toggle(){}}}}]));
  const c=vm.createContext({document:{querySelectorAll:()=>[],getElementById:k=>controls[k]}});
  const exec=s=>vm.runInContext(s,c);
  for(const file of ['map.js','market.js','households.js'])exec(fs.readFileSync(file,'utf8'));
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
  return {controls,exec};
}

test('map and list use inclusive minimums in all price modes and omit uncertain counts',()=>{
  const {controls,exec}=filterFixture();
  for(const mode of [6,7,4,5]){
    for(const [minimum,want] of [['',[0,1,2,3,4,5,6]],['500',[1,2,3]],['1000',[3]],['2000',[]]]){
      controls.minHouseholds.value=minimum;
      exec('setMode('+mode+')');
      assert.deepEqual(Array.from(exec('[...values.keys()]')),want);
      assert.deepEqual(Array.from(exec('ranked.map(r=>r[0])')),want);
    }
  }
});

test('households combine with district, area, price and transaction month',()=>{
  const {controls,exec}=filterFixture();
  controls.minHouseholds.value='500';controls.gu.value='송파구';
  controls.area.value='2';controls.budget.value='8';
  assert.equal(exec('setMode(6);ranked.map(r=>r[0]).join()'),'3');
  assert.equal(exec('setMode(7);values.size'),0);
  controls.budget.value='7';
  assert.equal(exec('setMode(4);ranked.map(r=>r[0]).join()'),'3');
  controls.period.value='2601';
  assert.equal(exec('render();ranked.length'),0);
  controls.period.value='2602';
  assert.equal(exec('render();ranked.map(r=>r[0]).join()'),'3');
});

test('search and selected complex follow the minimum and reset restores the full map',()=>{
  const {controls,exec}=filterFixture();
  controls.minHouseholds.value='1000';controls.query.value='단지';
  exec('apt=1;render();query()');
  assert.equal(exec('apt'),null);
  assert.match(controls.matches.innerHTML,/단지3/);
  assert.doesNotMatch(controls.matches.innerHTML,/단지[012456]/);
  exec('clearFilters(3)');
  assert.equal(controls.minHouseholds.value,'1000');
  exec('reset()');
  assert.equal(controls.minHouseholds.value,'');
  assert.equal(controls.period.value,'dec');
  assert.equal(exec('values.size'),7);
});

test('nearby pin groups and the visible list only offer qualifying complexes',()=>{
  const {controls,exec}=filterFixture();
  controls.minHouseholds.value='500';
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
  controls.minHouseholds.value='1000';
  exec('render()');
  assert.match(exec('marker'),/data-pin="3"/);
  assert.doesNotMatch(exec('marker'),/data-pack/);
  controls.minHouseholds.value='2000';
  exec('render()');
  assert.equal(exec('marker'),'');
  assert.equal(controls.visibleList.disabled,true);
});
