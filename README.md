# 서울아파트랩

[서울 아파트 가격 지도 열기](https://hardids.github.io/seoul-apt-lab/)

서울 25개 자치구의 아파트 매매가격을 비교하는 비영리 연구용 지도입니다. 정적 사이트이며 자동 갱신되지 않습니다.

- 휠 또는 두 손가락으로 지도를 확대합니다. 핀을 누르면 단지별 거래 내역과 면적·층별 추정가를 확인할 수 있습니다.
- +숫자는 가까운 다른 단지 수입니다. 누르면 목록이 열립니다.
- 지도를 축소하거나 전체 보기 버튼을 누르면 자치구별 중앙값이 표시됩니다.

## 데이터 해석

2026년 12월 추정가는 2025년 12월~2026년 11월의 서울 지상층 중개거래 61,513건으로 학습한 LightGBM 실험 결과입니다. 신고가 늦은 거래는 빠질 수 있습니다. 면적·예산 필터를 통과한 조합 중 가장 거래가 많았던 면적과 층 구간을 대표값으로 사용합니다. 실시간 매물 또는 호가가 아닙니다.

과거 예측가는 TabPFN Fast로 2025년 11월~2026년 10월의 해제 표시를 제외한 65,383건을 매월 직전 12개월 자료로 사후 검증한 값입니다. 실거래가와 과거 예측가는 거래 중앙값으로 표시합니다. 당시 신고 시점은 복원하지 못했습니다.

단지 위치는 지번 또는 단지 대표점이며 개별 동과 차이가 있습니다. 과거 거래 기록 5,929개 단지에 위치를 연결했습니다. 그중 5,673개 단지는 12월 추정가가 있습니다. 관심 단지는 현재 브라우저에만 저장됩니다.

## 실행 및 출처

저장소 루트에서 `python -m http.server 8000` 실행 후 http://localhost:8000/ 에 접속합니다. prices.bin은 가공된 JSON을 gzip 압축한 파일입니다. 별도 API 키는 필요하지 않습니다.

- [서울부동산정보광장](https://land.seoul.go.kr/land/rtms/transactionInfo.do) 아파트 매매 자료
- [서울시 공동주택 아파트 정보](https://data.seoul.go.kr/dataList/OA-15818/S/1/datasetView.do) 단지 정보 및 보조 좌표
- [geocoder-kr](https://github.com/gisman/geocoder-kr) 비영리 지번 좌표 대조
- [헤이집의 지번별 건물 정보](locations.md) 추가 25개 단지의 위치 대조
- [southkorea/seoul-maps](https://github.com/southkorea/seoul-maps) JUSO 2015 서울 자치구 경계
- [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 배경지도 및 [타일 이용 정책](https://operations.osmfoundation.org/policies/tiles/)
- [Leaflet](https://leafletjs.com/) 1.9.4 및 [Pretendard](https://github.com/orioncactus/pretendard) 1.3.9. 저작권 고지는 각 라이선스 파일에 포함했습니다.

