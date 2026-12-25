'use strict';

// One page view, one reserved slot. Filter changes never replace or reload a served ad.
function startPanelAd(hasSales){
 const panel=document.getElementById('panelSponsor');
 if(!panel || panel.dataset.started || location.origin!=='https://hardids.github.io' ||
    !['/seoul-apt-lab/','/seoul-apt-lab/index.html'].includes(location.pathname) ||
    !window.IntersectionObserver || !window.MutationObserver || navigator.globalPrivacyControl===true)return;
 const box=panel.querySelector('ins');
 if(!box)return;
 panel.dataset.started='yes';
 let loaded=false, loading=false, finished=false, visible=false;
 const io=new IntersectionObserver(entries=>{
  visible=entries[entries.length-1].isIntersecting;
  request()
 });
 function stop(){
  finished=true;
  io.disconnect();
  document.removeEventListener('visibilitychange',refresh)
 }
 function fail(){
  stop();
  panel.hidden=true
 }
 function refresh(){
  if(finished)return;
  visible=false;
  io.unobserve(panel);
  panel.hidden=!hasSales;
  if(hasSales)io.observe(panel)
 }
 function request(){
  if(finished || loading || !hasSales || !visible || panel.hidden ||
     document.visibilityState!=='visible' || box.clientWidth<250)return;
  if(!loaded){
   loading=true;
   const tag=document.createElement('script');
   tag.async=true;
   tag.crossOrigin='anonymous';
   tag.src='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='+box.dataset.adClient;
   tag.onerror=fail;
   tag.onload=()=>{loading=false;loaded=true;refresh()};
   document.head.appendChild(tag);
   return
  }
  stop();
  const status=new MutationObserver(()=>{
   const state=box.getAttribute('data-ad-status');
   if(state==='unfilled')panel.hidden=true;
   if(state)status.disconnect()
  });
  status.observe(box,{attributes:true,attributeFilter:['data-ad-status']});
  try{(window.adsbygoogle=window.adsbygoogle||[]).push({})}
  catch{status.disconnect();fail()}
 }
 document.addEventListener('visibilitychange',refresh);
 refresh();
 return available=>{hasSales=available;refresh()}
}
