'use strict';
let map,pins,outline,tiles,visible=[],chosen=new Map,values=new Map,city={},redrawId=0;
let mapStarting=false,earlyLayer=null,earlyGu='',earlyPick=null;
function bootMap(){
 mapStarting=true;
 const requested=new URLSearchParams(location.search).get('gu');
 earlyGu=gus.includes(requested)?requested:'';
 if(earlyGu)$('gu').innerHTML=opt(earlyGu,earlyGu);
 document.body.classList.replace('mapPending','mapStarting');
 document.querySelectorAll('header button,.tools,#modes').forEach(el=>el.inert=true);
 $('mapProgress').hidden=false;
 mapEvents();
 if(!earlyGu)initialView();
 else $('plus').disabled=$('minus').disabled=true;
}
function showEarlyLayer(data){
 if(!mapStarting||!data.rows.length)return;
 earlyLayer=data;
 if(earlyGu&&data.centers[earlyGu])map.setView(data.centers[earlyGu],13.75,{animate:false});
 $('plus').disabled=$('minus').disabled=false;
 $('mapProgress').textContent='실거래가 · 상세 자료 준비 중';
 $('loadStatus').textContent='가격표를 누르면 최근 365일 거래 요약을 볼 수 있습니다.';
 paint();
}
function paintEarly(){
 if(!earlyLayer)return;
 const bounds=map.getBounds(),rows=earlyLayer.rows.filter(r=>(!earlyGu||r[4]===earlyGu)&&bounds.contains(r[1]));
 pins.clearLayers();
 for(const {id:r} of clusterPoints(rows,r=>r[1])){
  const [id,pt,price,count,gu,dong,name]=r;
  const label=esc(name)+' · 실거래가 중앙값 '+money(price)+'원 · '+num(count)+'건';
  pin(pt,'<div class="flag"><button class="aprice" data-early="'+id+'" title="'+label+'" aria-label="'+label+'"><b>'+short(price)+'</b><span>'+esc(name)+'</span></button></div>','actual',0);
 }
}
function selectEarly(id){
 const r=earlyLayer?.rows.find(row=>row[0]===id);
 if(!r)return;
 map.closePopup();earlyPick=id;
 const [,pt,price,count,gu,dong,name]=r;
 L.popup({autoPan:false,closeButton:true}).setLatLng(pt)
  .setContent('<b>'+esc(name)+'</b><br>'+esc(gu+' '+dong)+' · 최근 365일 '+num(count)+'건<br>실거래가 중앙값 '+money(price)+'원')
  .on('remove',()=>{if(earlyPick===id)earlyPick=null}).openOn(map);
}
function finishMap(){
 for(const f of D.districts.features)city[f.properties.SIG_KOR_NM]=f;
 const pick=earlyLayer?.release===D.meta.run+'-'+D.meta.attempt?earlyPick:null;
 map.closePopup();
 if(earlyGu)$('gu').value=earlyGu;
 if(pick!=null&&liveGroups.has(pick))apt=pick;
 if(map.getZoom()==null){if(earlyGu)focusArea(earlyGu);else initialView()}
 mapStarting=false;
 $('plus').disabled=$('minus').disabled=false;
 render();
 earlyLayer=null;
 $('mapProgress').hidden=true;
 document.body.classList.remove('mapStarting');
 document.querySelectorAll('header button,.tools,#modes').forEach(el=>el.inert=false);
}
const modeName=()=>model===6?(trialMode()?'구별 후보':currentHorizon()?horizonLabel(currentHorizon())+' 예측가':'현재 추정가'):model===5?'과거 예측가':'실거래가';
function mapEvents(){
 map=L.map('street',{zoomControl:false,attributionControl:false,zoomSnap:.25,zoomDelta:1,minZoom:9.5,maxZoom:19,zoomAnimation:false,markerZoomAnimation:false,maxBounds:[[37.235,126.54],[37.89,127.44]],maxBoundsViscosity:1});
 L.control.attribution({prefix:false}).addTo(map);
 tiles=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'}).addTo(map);
 let ok=0;tiles.on('tileload',()=>ok++).on('load',()=>{if(!ok)toast('배경지도를 불러오지 못했습니다. 인터넷 연결을 확인하세요.')});
 outline=L.layerGroup().addTo(map);pins=L.layerGroup().addTo(map);
 map.on('moveend resize',()=>{cancelAnimationFrame(redrawId);redrawId=requestAnimationFrame(paint)});
 $('plus').onclick=()=>map.zoomIn();$('minus').onclick=()=>map.zoomOut();$('fit').onclick=()=>{
  if(mapStarting){earlyGu='';$('plus').disabled=$('minus').disabled=false;map.closePopup();$('gu').innerHTML=opt('','서울 전체');overview();return}
  apt=null;$('gu').value='';render();overview()
 };
 $('fit').title='서울 전체 보기';
 $('visibleList').onclick=()=>showUnits(visible,'지도 안의 단지');
 $('street').addEventListener('click',e=>{let b=e.target.closest('[data-pin],[data-pack],[data-city],[data-early]');if(!b)return;
 if(mapStarting){if(b.dataset.early!=null)selectEarly(+b.dataset.early);return}
 if(b.dataset.pin!=null)openApt(+b.dataset.pin,false,true);
 if(b.dataset.pack)showUnits(b.dataset.pack.split(',').map(Number),'가까운 단지');
 if(b.dataset.city)district(b.dataset.city)
 });
}
function overview(){map.fitBounds([[37.424,126.763],[37.704,127.19]],{padding:[26,46],maxZoom:11.75,animate:false})}
function initialView(){map.setView([37.5108,127.0882],15,{animate:false});paint()}
function focusArea(gu){if(!gu){overview();return}
 let bounds=L.geoJSON(city[gu]).getBounds();map.setView(bounds.getCenter(),13.75,{animate:false});paint()}
function filteredLocations(){
 const gu=$('gu').value;
 return [...values.keys()].filter(id=>D.coords[id]&&(!gu||A[id][0]===gu));
}
function focusFilteredResults(){
 if(map.getZoom()==null||visible.length||!Object.values(rangeFilters).some(Boolean))return;
 const points=filteredLocations().map(id=>D.coords[id]);
 if(!points.length)return;
 map.fitBounds(points,{padding:[46,78],maxZoom:15,animate:false});
 paint();
}
function focusUnit(id,keep){
 let pt=D.coords[id];
 if(!pt){focusArea(A[id][0]);toast('위치가 확인되지 않아 단지 정보만 표시합니다.');return}
 map.setView(pt,Math.max(map.getZoom(),keep?15:16.25),{animate:false});paint()
}
function focusStation(id){
 const info=subwayInfo(id),origin=D.coords[id];
 if(!origin||!info)return;
 const size=map.getSize(),x=Math.min(106,size.x*.24),y=Math.min(145,size.y*.34);
 map.fitBounds([origin,info.point],{paddingTopLeft:[x,y],paddingBottomRight:[x,y*.8],maxZoom:18,animate:false});
 paint();
 if(innerWidth<=920)$('street').scrollIntoView({block:'center'});
}
function paintStation(id,bounds){
 const info=subwayInfo(id);
 if(!info||!bounds.contains(info.point))return;
 const pos=map.latLngToContainerPoint(info.point),origin=map.latLngToContainerPoint(D.coords[id]);
 const above=pos.y<origin.y-28;
 L.polyline([D.coords[id],info.point],{interactive:false,weight:6,color:'#fff',opacity:.94}).addTo(outline);
 L.polyline([D.coords[id],info.point],{interactive:false,weight:3,color:'#00655b',dashArray:'6 6'}).addTo(outline);
 pin(info.point,'<div class="stationPin'+(above?' above':'')+'"><div>'+icon('train')+
  '<span>'+esc(info.name)+'<small>직선 '+num(info.meters)+'m</small></span></div></div>','',4000);
}
function drawMap(){
 values.clear();
 if(model===6){for(let [id,r] of chosen)values.set(id,selectedPrice(r,id))}
 else for(let [id,rows] of by(filtered,r=>r[0]))values.set(id,med(rows,model));
 syncOutlook();
 document.querySelectorAll('button[data-mode]').forEach(b=>{b.classList.toggle('on',+b.dataset.mode===(trialMode()?7:model));b.setAttribute('aria-pressed',+b.dataset.mode===(trialMode()?7:model))});
 if(map.getZoom()!=null)paint()
}
function pin(pt,html,cls,z){
 L.marker(pt,{keyboard:false,interactive:false,zIndexOffset:z,icon:L.divIcon({className:'apt-marker '+cls,iconSize:[0,0],html})}).addTo(pins)
}
function paint(){
 if(!map||map.getZoom()==null)return;
 if(mapStarting){paintEarly();return}
 pins.clearLayers();outline.clearLayers();
 let wide=map.getZoom()<12.5,bounds=map.getBounds(),gu=$('gu').value;
 // A longer station link may need a slightly wider view on phones.
 if(apt!==null&&D.coords[apt]&&map.getZoom()>=11.75&&bounds.contains(D.coords[apt]))wide=false;
 const all=filteredLocations(),constrained=Object.values(rangeFilters).some(Boolean);
 if(constrained&&all.length<=40)wide=false;
 visible=all.filter(i=>bounds.contains(D.coords[i])).sort((a,b)=>(groups.get(b)?.length||0)-(groups.get(a)?.length||0));
 $('visibleList').textContent='이 지역 단지 '+num(visible.length)+'곳 보기';
 $('visibleList').disabled=!visible.length;
 $('status').textContent=trialMode()?'구별 후보 · 비교용 가격':wide?'자치구를 누르면 단지가 표시됩니다':currentHorizon()?targetMonth(currentHorizon())+' 예측 · 면적·층별 대표값':model===6?'거래가 가장 많은 면적·층 기준':'단지별 거래 중앙값';
 $('street').classList.toggle('wide',wide);
 if(wide){
  const grouped=by(model===6?[...chosen.keys()]:filtered,r=>A[model===6?r:r[0]][0]);
  for(let g of gus){
   if(constrained&&((gu&&gu!==g)||!grouped.has(g)))continue;
   let rs=grouped.get(g)||[],v=model===6?median(rs.map(id=>values.get(id))):med(rs,model),[x,y]=centers[g];
   let poly=L.geoJSON(city[g],{style:{color:'white',weight:1.7,fillColor:v===null?'#ccd3db':colors[[7,10,15,20,Infinity].findIndex(t=>v<10000*t)],fillOpacity:.78}});
   poly.on('click',()=>district(g));outline.addLayer(poly);
   pin([37.71-y/2010,126.75+x/1600],'<button class="guPin" data-city="'+g+'">'+g+'<strong>'+short(v)+'</strong></button>','',0)
  }
  return
 }
 if(gu)L.geoJSON(city[gu],{interactive:false,style:{color:'#3d6ae0',weight:2,dashArray:'6 8',fillOpacity:0}}).addTo(outline);
 let sorted=visible.slice().sort((i,j)=>(i===apt?-1:j===apt?1:0));
 for(let {id,ids} of clusterPoints(sorted,id=>D.coords[id])){
  let name=esc(A[id][2]),v=short(values.get(id)),more=ids.length-1;
  let extra=more?'<button class="pack" data-pack="'+ids.join(',')+'" title="주변 단지 '+more+'곳 더 보기" aria-label="주변 단지 '+more+'곳 더 보기">+'+more+'</button>':'';
  let label=model===6?esc(unitText(id,chosen.get(id)[0],true))+' · '+bands[chosen.get(id)[1]]:'거래 중앙값';
  label=complexFacts(id)+' · '+esc(subwayText(id))+' · '+label;
  pin(D.coords[id],'<div class="flag"><button class="aprice" title="'+name+' · '+label+' · '+v+'" data-pin="'+id+'" aria-label="'+name+' '+label+' '+modeName()+' '+v+'"><b>'+v+'</b><span>'+name+'</span></button>'+extra+'</div>',(id===apt?'selected ':'')+(model===4?'actual':''),id===apt?3000:0)
 }
 if(apt!==null&&visible.includes(apt))paintStation(apt,bounds);
 if(!visible.length)$('status').textContent='표시할 단지가 없습니다. 위치나 필터를 변경하세요.'
}
function clusterPoints(items,coords){
 const points=[],narrow=map.getSize().x<570,w=narrow?91:111,h=narrow?63:70;
 for(const id of items){
  const p=map.latLngToContainerPoint(coords(id));
  const coll=points.find(q=>Math.abs(q.p.x-p.x)<w&&Math.abs(q.p.y-p.y)<h);
  if(coll)coll.ids.push(id);
  else points.push({id,p,ids:[id]})
 }
 return points
}
function showUnits(ids,title){
 const summary=rangeSummary();
 const scope=summary?esc(summary)+' · ':'';
 modal(title+' '+num(ids.length)+'곳','<p>'+modeName()+' · '+scope+(model===6?'가장 많이 거래된 면적과 층 구간':'선택한 조건의 거래 중앙값')+'</p><div id="mapUnits"></div><button class="primary" id="nextUnits">더 보기</button>');
 let i=0;function next(){
 $('mapUnits').insertAdjacentHTML('beforeend',ids.slice(i,i+60).map(unitRow).join(''));
 i+=60;$('nextUnits').hidden=i>=ids.length}
 $('nextUnits').onclick=next;next()
}
function unitRow(id){
 let a=A[id],u=chosen.get(id);
 return '<button class="row" data-place="'+id+'"><span class="name">'+esc(a[2])+'<small>'+esc(a[0]+' '+a[1])+' · '+complexFacts(id)+'</small>'+subwayRow(id)+(model===6?'<small>'+esc(unitText(id,u[0],true))+' · '+bands[u[1]]+'</small>':'')+'</span><span class="tail blue">'+short(values.get(id))+'</span>'+icon('right')+'</button>'
}
