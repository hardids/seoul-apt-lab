'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../sponsor.js'),'utf8');

// Network-free. No real ad code is downloaded or executed.
function fixture(options={}){
 const scripts=[];
 const box={clientWidth:350,dataset:{adClient:'example'},getAttribute(){return this.state}};
 const panel={dataset:{},hidden:true,querySelector:()=>box};
 let observe,mutate,change;
 class Observer{
  constructor(fn){observe=fn}
  observe(){}
  unobserve(){}
  disconnect(){}
 }
 class Monitor{
  constructor(fn){mutate=fn}
  observe(){}
  disconnect(){}
 }
 const document={
  visibilityState:'visible',getElementById:()=>panel,createElement:()=>({}),
  head:{appendChild:tag=>scripts.push(tag)},
  addEventListener(_,fn){change=fn}, removeEventListener(){change=undefined}
 };
 const context={
  location:{origin:'https://hardids.github.io',pathname:'/seoul-apt-lab/',...options.location},
  document, navigator:{globalPrivacyControl:options.gpc},
  IntersectionObserver:Observer, MutationObserver:Monitor
 };
 context.window=context;
 vm.runInNewContext(script,context);
 const update=context.startPanelAd(options.active!==false);
 return {document,scripts,box,panel,update,again:context.startPanelAd,
  seen(isIntersecting=true){observe?.([{isIntersecting}])},
  resume(){change?.()},
  status(v){box.state=v;mutate()},
  count(){return context.adsbygoogle?.length||0}
 }
}

test('no script on other paths, previews, empty results or a GPC opt-out',()=>{
 for(const opts of [{location:{origin:'http://localhost'}},{location:{pathname:'/other/'}},{active:false},{gpc:true}]){
  const f=fixture(opts);
  f.seen();
  assert.equal(f.scripts.length,0);
  assert.equal(f.panel.hidden,true)
 }
});

test('wait for visibility, space and results, including during async load',()=>{
 const f=fixture();
 f.seen(false);
 f.box.clientWidth=200;f.seen();
 f.document.visibilityState='hidden';f.box.clientWidth=320;f.seen();
 assert.equal(f.scripts.length,0);
 f.document.visibilityState='visible';f.resume();f.seen();f.seen();
 assert.equal(f.scripts.length,1);
 f.update(false);f.scripts[0].onload();f.seen();
 assert.equal(f.count(),0);
 assert.equal(f.panel.hidden,true);
 f.update(true);f.seen();
 assert.equal(f.count(),1);
 f.status('filled');
 f.again(true);f.update(false);f.update(true);f.seen();
 assert.equal(f.panel.hidden,false);
 assert.equal(f.scripts.length,1);
 assert.equal(f.count(),1)
});

test('collapse unfilled slots or blocked scripts, without retries',()=>{
 for(const failed of [true,false]){
  const f=fixture();
  f.seen();
  if(failed)f.scripts[0].onerror();
  else{f.scripts[0].onload();f.seen();f.status('unfilled')}
  f.update(true);f.seen();
  assert.equal(f.panel.hidden,true);
  assert.equal(f.scripts.length,1);
  assert.equal(f.count(),failed?0:1)
 }
});
