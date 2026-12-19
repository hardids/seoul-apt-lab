'use strict';
function individualHouseholds(id){
 const row=D.households?.[id];
 // A combined count cannot establish the size of an individual complex.
 return row&&row[3]!=='통합'&&Number.isSafeInteger(row[0])&&row[0]>0?row[0]:null;
}
function complexFacts(id){
 const year=A[id][4];
 return householdText(id)+(Number.isInteger(year)&&year>0?' · '+year+'년 준공':'');
}
function householdText(id){
 const row=D.households?.[id];
 return row&&Number.isSafeInteger(row[0])&&row[0]>0?(row[3]==='통합'?'통합 ':'')+num(row[0])+'세대':'세대수 미확인';
}
function householdFacts(id){
 const text=householdText(id),row=D.households?.[id],year=A[id][4];
 const yearText=year?'<span>'+year+'년 준공</span>':'';
 if(text==='세대수 미확인')return '<div class="hhFacts hhMissing">'+text+yearText+'</div>';
 const [,ref,url,,note]=row;
 const source=url?ref:'한국부동산원 공동주택 단지 식별정보';
 const link=url||'https://www.data.go.kr/data/15106861/fileData.do';
 const scope=url?'':'공시 단지별 주거용 세대수입니다. 관리사무소가 묶어 관리하는 범위와 다를 수 있습니다.';
 return '<details class="hhDetails"><summary class="hhFacts"><strong>'+text+'</strong>'+yearText+
  '<small>세대수 기준'+icon('right')+'</small></summary><div class="hhSource">'+
  (note?esc(note)+' ':'')+scope+'<div><a target="_blank" rel="noopener noreferrer" href="'+esc(link)+'">'+esc(source)+' ↗</a></div>'+
  (url?'':'<small>단지고유번호 '+esc(ref.split(' ').join(' · '))+'</small>')+'</div></details>';
}
