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
 const panel={dataset:{},hidden:true,querySelector:()=>box,isConnected:true,
  getBoundingClientRect:()=>({top:options.top??200,bottom:310})};
 const story={getClientRects:()=>options.invisible?[]:[1]};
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
  visibilityState:'visible',getElementById:()=>options.missing?null:story,
  querySelector:()=>panel,querySelectorAll:()=>Array(options.rows??25),createElement:()=>({}),
  head:{appendChild:tag=>scripts.push(tag)},
  addEventListener(_,fn){change=fn}, removeEventListener(){change=undefined}
 };
 const context={
  location:{origin:'https://hardids.github.io',pathname:'/seoul-apt-lab/report.html',...options.location},
  document, navigator:{globalPrivacyControl:options.gpc},
  IntersectionObserver:Observer, MutationObserver:Monitor
 };
 context.window=context;context.innerHeight=800;
 context.top=options.frame?{}:context;context.self=context;
 vm.runInNewContext(script,context);
 return {document,scripts,box,panel,again:()=>vm.runInNewContext(script,context),
  seen(isIntersecting=true){observe?.([{isIntersecting}])},
  resume(){change?.()},
  status(v){box.state=v;mutate()},
  count(){return context.adsbygoogle?.length||0}
 }
}

test('no ad unit or script in map, filter, informational and district pages',()=>{
 for(const file of ['index.html','app.js','methods.html','privacy.html','pipeline/district.html']){
  const code=fs.readFileSync(path.join(__dirname,'..',file),'utf8');
  assert.doesNotMatch(code,/googlesyndication|data-ad-slot|adsbygoogle|sponsor\.js|startPanelAd/);
 }
});

test('reject previews, map, incomplete reports, frames, queries or GPC',()=>{
 for(const opts of [{location:{origin:'http://localhost'}},{location:{pathname:'/seoul-apt-lab/'}},
   {location:{search:'?gu=test'}},{missing:true},{rows:24},{frame:true},{invisible:true},{gpc:true}]){
  const f=fixture(opts);
  f.seen();
  assert.equal(f.scripts.length,0);
  assert.equal(f.panel.hidden,true)
 }
});

test('wait for space, viewport and visibility before and during asynchronous load',()=>{
 const offscreen=fixture({top:1100});offscreen.seen();assert.equal(offscreen.scripts.length,0);
 const f=fixture();
 f.seen(false);
 f.box.clientWidth=200;f.seen();
 f.document.visibilityState='hidden';f.box.clientWidth=320;f.seen();
 assert.equal(f.scripts.length,0);
 f.document.visibilityState='visible';f.resume();f.seen();f.seen();
 assert.equal(f.scripts.length,1);
 f.document.visibilityState='hidden';f.scripts[0].onload();f.seen();
 assert.equal(f.count(),0);
 assert.equal(f.panel.hidden,true);
 f.document.visibilityState='visible';f.resume();f.seen();
 assert.equal(f.count(),1);
 f.status('filled');
 f.again();f.resume();f.seen();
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
  f.again();f.seen();
  assert.equal(f.panel.hidden,true);
  assert.equal(f.scripts.length,1);
  assert.equal(f.count(),failed?0:1)
 }
});
