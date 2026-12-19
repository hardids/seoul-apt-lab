'use strict';
const marketNames={J:'전세가율',R:'주택담보대출금리',V:'거래량',W:'주간 매매지수'};
function marketLabel(){
 return [...D.meta.market.active].map(k=>marketNames[k]).join(' · ');
}
function leasePercent(id,area){
 if(id==null || area==null)return null;
 return D.jeonse[id]?.[Math.floor(area)]??null;
}
function marketRatio(gu,id,area){
 if(id!=null)return leasePercent(id,area);
 const ratios=Object.entries(D.jeonse).filter(([key])=>gu==='서울'||A[key][0]===gu)
   .flatMap(([,values])=>Object.values(values));
 return ratios.length?median(ratios):null;
}
function marketPanel(gu,id,area){
 const m=D.meta.market, d=m.districts[gu], ratio=marketRatio(gu,id,area);
 const tile=(key,value,period)=>'<div><dt>'+marketNames[key]+'</dt><dd>'+value+'</dd><small>'+period+'</small></div>';
 const label=id==null?'면적별 비율 중앙값':Math.floor(area)+'㎡대 · 해당 단지';
 const change=(d.weekPct>0?'+':'')+d.weekPct.toFixed(2)+'%';
 return '<section class="block marketPanel"><div class="between"><h2>'+esc(gu)+' 시장 지표</h2>'+
  '<button class="more" id="marketInfo">기준과 출처'+icon('right')+'</button></div><dl class="marketGrid">'+
  tile('R',m.rate.toFixed(2)+'%',Math.floor(m.rateMonth/100)+'.'+String(m.rateMonth).slice(4)+' · 전국')+
  tile('W',d.index.toFixed(2),fullDay(m.week).slice(5)+' · 전주 대비 '+change)+
  tile('J',ratio==null?'자료 부족':ratio.toFixed(1)+'%',label)+
  tile('V',num(d.volume)+'건',fullDay(m.volumeFirst).slice(5)+' ~ '+fullDay(m.volumeLast).slice(5))+
  '</dl><p class="marketActive">예측에 반영한 지표</p><p class="marketTags">'+marketLabel()+'</p></section>';
}
function marketInfo(gu,id,area){
 const m=D.meta.market, d=m.districts[gu];
 const used=k=>m.active.includes(k)?'예측 반영':'참고용';
 const link=(url,label)=>'<a target="_blank" rel="noopener" href="'+url+'">'+label+' ↗</a>';
 const ratio=marketRatio(gu,id,area);
 modal('시장 지표 기준과 출처',
  '<h2>'+esc(gu)+' · '+fullDay(D.meta.last)+' 기준</h2>'+
  '<p>전국 금리와 지역별 시장 지표를 매일 확인합니다. 공표일과 계약일이 달라 지표마다 기준 기간이 다릅니다.</p>'+
  '<h3>주택담보대출금리 · '+used('R')+'</h3><p>'+Math.floor(m.rateMonth/100)+'년 '+(m.rateMonth%100)+'월 전국 예금은행 신규 취급액 기준 연 '+m.rate.toFixed(2)+'%입니다. 금리 수준과 1개월·3개월 전 대비 변화를 계산합니다.<br>'+
  link('https://www.bok.or.kr/portal/bbs/B0000501/view.do?menuNo=200690&nttId='+m.rateId,'한국은행')+' · '+fullDay(m.ratePublished)+' 발표</p>'+
  '<h3>주간 매매지수 · '+used('W')+'</h3><p>'+fullDay(m.week)+' 아파트 매매가격지수 '+d.index.toFixed(2)+' · 4주 변동률 '+(d.fourWeekPct>0?'+':'')+d.fourWeekPct.toFixed(2)+'%입니다. 자치구의 1·4·12주와 서울 전체의 4주 변동률을 계산합니다.<br>'+
  link('https://www.reb.or.kr/r-one/portal/bbs/rpt/selectBulletinPage.do?bbsCd=RPT&seq=3140','한국부동산원')+' · '+fullDay(m.weekPublished)+' 발표</p>'+
  '<h3>전세가율 · '+used('J')+'</h3><p>'+(ratio==null?'일치하는 거래가 부족합니다.':(id==null?'이 지역의 단지·면적별 비율 중앙값은 ':Math.floor(area)+'㎡대 이 단지의 전세가율은 ')+ratio.toFixed(1)+'%입니다.')+
  ' 같은 단지에서 전용면적의 정수 부분이 같은 거래를 모아 ㎡당 전세 보증금 중앙값을 ㎡당 매매가 중앙값으로 나눕니다. 월세와 단지를 구분할 수 없는 사례는 제외합니다.<br>'+
  link('https://land.seoul.go.kr/land/rent/rentApartment.do','서울시 전세 실거래')+' · '+fullDay(m.jeonseFirst)+' ~ '+fullDay(m.volumeLast)+'</p>'+
  '<h3>거래량 · '+used('V')+'</h3><p>해제된 거래를 제외한 지상층 중개 매매 '+num(d.volume)+'건입니다. 최근 30일은 신고 지연을 고려해 전세가율과 거래량 집계에서 제외합니다. 지도 필터와 별도로 지역 전체를 집계합니다.<br>'+
  link('https://land.seoul.go.kr/land/rtms/transactionInfo.do','서울시 매매 실거래')+' · '+fullDay(m.volumeFirst)+' ~ '+fullDay(m.volumeLast)+'</p>');
}
