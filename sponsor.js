'use strict';

// The panel is rendered often. Keep a single ad outside its replaceable content.
function startPanelAd(){
 const panel=document.getElementById('panelSponsor');
 if(!panel || panel.dataset.started || location.origin!=='https://hardids.github.io' ||
    !['/seoul-apt-lab/','/seoul-apt-lab/index.html'].includes(location.pathname) ||
    !window.IntersectionObserver)return;
 panel.dataset.started='yes';
 const box=panel.querySelector('ins');
 const request=()=>{
  if(box.clientWidth<250 || document.visibilityState!=='visible')return;
  io.disconnect();
  document.removeEventListener('visibilitychange',resume);
  const status=new MutationObserver(()=>{
   const state=box.getAttribute('data-ad-status');
   if(state==='unfilled')panel.hidden=true;
   if(state)status.disconnect();
  });
  status.observe(box,{attributes:true,attributeFilter:['data-ad-status']});
  const fail=()=>{status.disconnect();panel.hidden=true};
  const tag=document.createElement('script');
  tag.async=true;
  tag.crossOrigin='anonymous';
  tag.src='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='+box.dataset.adClient;
  tag.onerror=fail;
  tag.onload=()=>{
   try{(window.adsbygoogle=window.adsbygoogle||[]).push({})}
   catch{fail()}
  };
  document.head.appendChild(tag)
 };
 const resume=()=>{io.unobserve(panel);io.observe(panel)};
 const io=new IntersectionObserver(entries=>{
  if(entries.some(item=>item.isIntersecting))request()
 });
 panel.hidden=false;
 if(box.clientWidth<250){panel.hidden=true;return}
 document.addEventListener('visibilitychange',resume);
 io.observe(panel)
}
