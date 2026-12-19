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
