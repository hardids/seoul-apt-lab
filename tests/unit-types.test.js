'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function browser(localStorage) {
  const unitTypes = {byApt:{0:{
    45984:[['45A','45.9844','2020950047'],['45B','45.9844','2022000129']],
    49984:[['49E','49.9840','2020950047'],['49E','49.9840','2022000129']],
    49990:[['49I','49.9902','2020950047']]
  },1:{59250:[['79B','59.2500','ref-100692']]}},sources:{
    '2020950047':['도시형생활주택','<공고>','https://www.data.go.kr/'],
    '2022000129':['아파트','공고','https://www.data.go.kr/'],
    'ref-100692':['공급형 참고','공급형 안내','https://www.aldongsan.com/']
  }};
  const ctx = vm.createContext({D:{unitTypes},localStorage,icon:()=>'',esc:x=>String(x).replaceAll('<','&lt;')});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../unit-types.js'),'utf8'),ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../households.js'),'utf8'),ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../subway.js'),'utf8'),ctx);
  return ctx;
}

test('similar areas stay distinct, with no extrapolation across buildings or precision',()=>{
  const w=browser();
  assert.match(w.unitText(0,49.984),/49\.984㎡ · 49E/);
  assert.match(w.unitText(0,49.99),/49\.99㎡ · 49I/);
  for (const a of [49.98,49.985,49.9844,NaN,Infinity,null,'49.984']) {
    assert.equal(w.unitRows(w.D.unitTypes,0,a).length,0);
  }
  assert.equal(w.typeText(1,49.984),'타입 미확인');
  assert.equal(w.unitRows(undefined,0,49.984).length,0);
});

test('retain every candidate and both public source numbers',()=>{
  const w=browser(), evidence=w.typeEvidence(0,45.984);
  assert.match(w.unitText(0,45.984),/45A \/ 45B 후보/);
  assert.match(evidence,/45\.9844.+2020950047.+2022000129/);
  assert.ok(!evidence.includes('<공고>'));
  assert.match(w.calculatorType(0,45.984),/여러 타입/);
  assert.equal(w.describeType(w.D.unitTypes,0,49.984).multiple,false);
  assert.equal(w.unitRows(w.D.unitTypes,0,49.984).length,2);
});

test('supply references never become a private-area letter, unknown is explicit',()=>{
  const w=browser();
  assert.match(w.typeText(1,59.25),/참고.*79B/);
  assert.doesNotMatch(w.typeText(1,59.25),/59B/);
  assert.match(w.typeCell(0,59.25),/미확인/);
  assert.match(w.typeEvidence(1,59.25),/공급형 안내/);
  w.D={};
  assert.equal(w.typeText(0,45.984),'타입 미확인');
});

test('a floor plan and its precise private area have separate sources',()=>{
  const w=browser(), c=w.D.unitTypes;
  c.sources['ref-plan']=['평면도 참고','서초네이처힐5단지 전용면적별 타입 안내',
    'https://aptgin.com/home/popup/pp_danji/apt/am16913em0',false,'지번 일치',
    ['평면도 18~19쪽','https://example.org/plan.pdf#page=18']];
  c.byApt[2]={114950:[['114A','114.9500','ref-plan']],114980:[['114B','114.9800','ref-plan']]};
  assert.equal(w.unitText(2,114.95),'114.95㎡ · 참고 · 114A');
  assert.equal(w.typeText(2,114.98),'참고 · 114B');
  assert.equal(w.typeText(2,114.96),'타입 미확인');
  assert.deepEqual(Array.from(w.apartmentAliases(c,2)),['서초네이처힐5단지']);
  const evidence=w.typeEvidence(2,114.95);
  assert.match(evidence,/plan\.pdf#page=18.+평면도 18~19쪽/);
  assert.match(evidence,/aptgin\.com.+부동산지인 · 전용면적 확인/);
});

test('verified alternate names are searchable, independent of the price index',()=>{
  const w=browser();
  w.D.unitTypes.sources['ref-100692'][1]='상계주공6단지 공급면적별 평형 안내';
  assert.deepEqual(Array.from(w.apartmentAliases(w.D.unitTypes,1)),['상계주공6단지']);
  assert.deepEqual(Array.from(w.apartmentAliases(w.D.unitTypes,0)),[]);
  assert.deepEqual(Array.from(w.apartmentAliases(undefined,0)),[]);
});

test('coverage counts trades once, even with multiple types or repeated notices',()=>{
  const w=browser();
  const rows=[[0,1,45.984],[0,2,49.984],[1,1,59.25],[0,3,40.91]];
  assert.deepEqual({...w.unitCoverage(rows,w.D.unitTypes)},
    {total:4,notice:2,reference:1,letter:3,multiple:1});
});

test('directory links prices by actual area only, including index zero',()=>{
  const w=browser(), el={};
  Object.assign(w,{A:[['중구','입정동','예시','280',2023]],liveGroups:new Map([[0,[[0,0,45.984]]]]),
    E:{0:[[45.984,0]]},histGroups:new Map([[0,[[0,0,44.99]]]]),
    by:r=>new Map([[r[0][2],r]]),$:id=>el[id]??={},modal:(title,html)=>{el.content=html}});
  w.typeDetail(0);
  assert.match(el.content,/data-unit-price="0" data-sqm="45\.984"/);
  assert.doesNotMatch(el.content,/data-sqm="49\.984"/);
  assert.match(el.content,/44\.99㎡/);
  assert.match(el.content,/타입 미확인/);
  assert.match(el.content,/세대수 미확인/);
  assert.match(el.content,/49I/);
});

test('local notes use building identity, reject markup and yield to public evidence',()=>{
  const storage={getItem(key){return this[key]},setItem(key,value){this[key]=value}};
  const a=['중구','입정동','예시','1',2024], b=['중구','입정동','예시','2',2024];
  const first=browser(storage);
  first.A=[a,b];
  assert.match(first.setUnitNote(0,40.91,'40A / 40B'),/저장했습니다/);
  assert.match(first.typeText(0,40.91),/내 기록 · 40A \/ 40B/);
  assert.equal(first.typeText(0,40.911),'타입 미확인');
  assert.equal(first.typeText(1,40.91),'타입 미확인');
  first.setUnitNote(0,40.91,'<a href="sample">');
  assert.doesNotMatch(first.typeMarkup(0,40.91),/href/);
  assert.match(first.setUnitNote(0,49.99,'49A'),/수정할 수 없습니다/);
  const second=browser(storage);
  second.A=[b,a];
  assert.match(second.typeText(1,40.91),/내 기록/);
  second.D.unitTypes.byApt[1][40910]=[['40C','40.9100','2022000129']];
  assert.equal(second.typeText(1,40.91),'40C');
  first.setUnitNote(0,40.91,'');
  assert.equal(first.typeText(0,40.91),'타입 미확인');
});

test('a shared notice is marked and does not add unobserved types to individual sites',()=>{
  const w=browser(), el={};
  w.D.unitTypes.sources['2020950047'][3]=true;
  w.D.unitTypes.sources['2022000129'][3]=true;
  Object.assign(w,{A:[['중구','입정동','예시','280',2023]],liveGroups:new Map([[0,[[0,0,45.984]]]]),
    E:{},histGroups:new Map(),by:r=>new Map([[r[0][2],r]]),
    $:id=>el[id]??={},modal:(title,html)=>{el.content=html}});
  w.typeDetail(0);
  assert.match(el.content,/공통 공고/);
  assert.doesNotMatch(el.content,/49I/);
});
