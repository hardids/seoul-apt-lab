'use strict';

function subwayMeters(id){
 const row=D.subway?.nearest?.[id];
 return row&&D.subway.stations?.[row[0]]&&Number.isSafeInteger(row[1])&&row[1]>=0?row[1]:null;
}
function subwayInfo(id){
 const meters=subwayMeters(id);
 if(meters==null)return null;
 const [name,line,lat,lon]=D.subway.stations[D.subway.nearest[id][0]];
 return {name,line,meters,point:[lat,lon]};
}
function subwayLimit(meters){
 return (meters>=1000&&meters%100===0?meters/1000+'km':num(meters)+'m')+' 이내';
}
function subwayText(id){
 const info=subwayInfo(id);
 return info?info.name+' · 직선 '+num(info.meters)+'m':'가까운 역 미확인';
}
function subwayRow(id){
 return '<small class="subwayRow">'+esc(subwayText(id))+'</small>';
}
function subwayGuide(){
 const date=D.subway?.updated;
 return '단지 대표 위치에서 가장 가까운 역 좌표까지의 직선거리를 1m 단위로 올림했습니다. 동별 위치와 출입구까지의 실제 도보 거리는 다를 수 있습니다. '+
  '환승역은 가장 가까운 좌표의 노선을 표시합니다. 서울 밖 수도권 역도 포함하며 과거 가격 지도에도 같은 역 자료를 씁니다.'+
  '<div><a target="_blank" rel="noopener noreferrer" href="https://data.seoul.go.kr/dataList/OA-21232/S/1/datasetView.do">서울시 역사마스터 정보'+
  (date?' · '+esc(fullDay(date)):'')+' ↗</a></div>';
}
function subwayFacts(id,onMap=false){
 const info=subwayInfo(id);
 if(!info)return '<div class="hhFacts hhMissing">가까운 지하철역 미확인</div>';
 const special=A[id][2]==='이문아이파크자이2단지'&&A[id][3]==='142-1';
 return '<div class="subwayFacts"><div class="stationLine">'+icon('train')+'<strong>'+esc(info.name)+'</strong>'+
  '<span>'+esc(info.line)+'</span><b>직선 '+num(info.meters)+'m</b></div>'+
  (special?'<div class="stationNote">거래 지번과 달라 2단지 도로명주소인 이문로 150을 기준으로 계산했습니다.</div>':'')+
  '<div class="stationActions"><details class="hhDetails"><summary class="hhFacts"><small>거리 기준'+icon('right')+'</small></summary>'+
  '<div class="hhSource">'+subwayGuide()+'</div></details>'+
  (onMap?'<button id="showStation" type="button">'+icon('map')+'역 위치 보기</button>':'')+'</div></div>';
}
