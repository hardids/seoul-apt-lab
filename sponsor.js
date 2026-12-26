'use strict';

// Only the complete, static Seoul report has a placement. Never share it with the map.
(() => {
 const slot = document.querySelector('#reportSponsor');
 const box = slot?.querySelector('ins');
 const story = document.getElementById('breadth');
 const eligible = () => location.origin === 'https://hardids.github.io' &&
   location.pathname === '/seoul-apt-lab/report.html' && !location.search &&
   window.top === window.self && navigator.globalPrivacyControl !== true &&
   document.visibilityState === 'visible' && story?.getClientRects().length &&
   document.querySelectorAll('.districtIndex tbody tr').length === 25 &&
   slot.isConnected && box.clientWidth >= 250;
 if (!box || !story || slot.dataset.started ||
     !window.IntersectionObserver || !window.MutationObserver) return;
 slot.dataset.started = 'yes';
 let loading = false, ready = false, done = false;
 const io = new IntersectionObserver(entries => {
   if (entries[entries.length - 1].isIntersecting) request();
 });
 function stop() {
   done = true;
   io.disconnect();
   document.removeEventListener('visibilitychange', observe);
 }
 function fail() {
   stop();
   slot.hidden = true;
 }
 function observe() {
   if (done) return;
   io.disconnect();
   slot.hidden = false;
   if (!eligible()) { slot.hidden = true; return; }
   io.observe(slot);
 }
 function request() {
   if (loading || done || slot.hidden || !eligible()) return;
   const rect = slot.getBoundingClientRect();
   if (rect.bottom <= 0 || rect.top >= window.innerHeight) return;
   if (!ready) {
     loading = true;
     const tag = document.createElement('script');
     tag.async = true;
     tag.crossOrigin = 'anonymous';
     tag.src = 'https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=' + box.dataset.adClient;
     tag.onerror = fail;
     tag.onload = () => { loading = false; ready = true; observe(); };
     document.head.appendChild(tag);
     return;
   }
   stop();
   const status = new MutationObserver(() => {
     const state = box.getAttribute('data-ad-status');
     if (state === 'unfilled') slot.hidden = true;
     if (state) status.disconnect();
   });
   status.observe(box, {attributes:true, attributeFilter:['data-ad-status']});
   try { (window.adsbygoogle = window.adsbygoogle || []).push({}); }
   catch { status.disconnect(); fail(); }
 }
 document.addEventListener('visibilitychange', observe);
 observe();
})();
