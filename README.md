# 서울아파트랩

[서울 아파트 가격 지도 열기](https://hardids.github.io/seoul-apt-lab/)

서울 25개 자치구의 아파트 실거래가와 추정가를 비교하는 비영리 연구용 지도입니다. [갱신 내역](https://hardids.github.io/seoul-apt-lab/status.json)과 [자동 실행 결과](https://github.com/hardids/seoul-apt-lab/actions/workflows/daily.yml)를 확인할 수 있습니다.

- 휠 또는 두 손가락으로 지도를 확대합니다. 핀을 누르면 단지별 거래 내역과 면적·층별 추정가를 확인할 수 있습니다.
- +숫자는 가까운 다른 단지 수입니다. 누르면 목록이 열립니다.
- 지도를 축소하거나 전체 보기 버튼을 누르면 자치구별 중앙값이 표시됩니다.

## 매일 갱신하는 자료

한국시간 오전 7시 17분에 GitHub Actions 실행을 예약했습니다. 당일 배포가 확인되지 않으면 낮 12시 47분에 다시 시도합니다. 실제 시작과 배포 시각은 GitHub 대기열과 원천 서비스 상태에 따라 달라집니다. PC를 켜둘 필요가 없습니다.

1. 서울부동산정보광장에서 수집일을 포함한 365일의 아파트 매매 신고 자료를 자치구별로 다시 조회합니다. 새 신고와 정정 내용을 반영하고 계약해제일이 있는 거래를 제외합니다. 같은 조건으로 여러 건이 거래될 수 있어 임의로 중복 제거하지 않습니다. 중개사 소재지, 동별 상세 정보, 매도자·매수자 구분은 사이트에 싣지 않습니다.
2. 실거래가 화면은 유효한 중개거래와 직거래를 모두 포함합니다. 최신 추정가는 지상층 중개거래에 한해 법정동, 전용면적, 층 구간, 준공연도, 계약월을 사용합니다. LightGBM으로 ㎡당 가격의 로그를 학습하고 단지별 잔차 중앙값에 n/(n+1)을 곱해 보정합니다. 관측된 면적·층 조합을 수집일 기준으로 다시 추정합니다. 예산·면적에 맞는 조합 중 거래가 가장 많았던 조합이 단지 대표값입니다.
3. 성과 확인용 모델은 수집일 59일 전부터 30일 전까지의 거래를 분리하고 그보다 앞선 자료만 학습합니다. 검증은 학습 이력이 있는 단지에서 이루어진 거래에 한정합니다. 최근 신고와 해제 정보가 사후 반영되는 한계가 있습니다. 실제 매물 호가나 수익을 보장하지 않습니다.
4. 25개 구별 거래 수, 계약 기간, 최근 계약일과 학습·추정 결과를 검사합니다. 검사를 통과한 정적 파일만 GitHub Pages에 배포합니다. 사이트의 상태 파일을 확인한 뒤 저장소의 `last-published.json`에 배포 통계를 기록합니다. 수집 또는 검증 실패 시 기존 공개본을 유지합니다.

## 고정된 연구 자료와 위치

과거 예측가는 TabPFN Fast로 2025년 11월~2026년 10월의 해제 표시를 제외한 65,383건을 매월 직전 12개월 자료로 사후 검증한 값입니다. 실거래가와 과거 예측가는 거래 중앙값으로 표시합니다. 당시 신고 시점은 복원하지 못했습니다.

단지 위치는 지번 또는 단지 대표점이며 개별 동과 차이가 있습니다. 좌표가 없는 새 단지는 검색과 목록에서 확인할 수 있습니다. 지도에 추가하려면 검증된 자치구, 법정동, 단지명, 지번, 위도, 경도를 `pipeline/locations.json`에 등록합니다. 관심 단지는 현재 브라우저에 저장됩니다.

## 실행 및 출처

저장소 루트의 `prices.bin`은 고정된 기존 연구 데이터와 위치 정보가 든 초기 자료입니다. 최신 자료는 매일 생성되는 배포본의 `prices.bin`에 있습니다. Python 3.12로 아래 명령을 순서대로 실행하고 http://localhost:8000/ 에 접속합니다. 별도 API 키는 필요하지 않습니다.

```sh
python -m pip install -r pipeline/requirements.txt
python pipeline/collect.py
python pipeline/build.py
python pipeline/check.py
python -m http.server 8000 --directory _site
```

- [서울부동산정보광장](https://land.seoul.go.kr/land/rtms/transactionInfo.do) 아파트 매매 자료
- [서울시 공동주택 아파트 정보](https://data.seoul.go.kr/dataList/OA-15818/S/1/datasetView.do) 단지 정보 및 보조 좌표
- [geocoder-kr](https://github.com/gisman/geocoder-kr) 비영리 지번 좌표 대조
- [헤이집의 지번별 건물 정보](locations.md) 추가 25개 단지의 위치 대조
- [southkorea/seoul-maps](https://github.com/southkorea/seoul-maps) JUSO 2015 서울 자치구 경계
- [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 배경지도 및 [타일 이용 정책](https://operations.osmfoundation.org/policies/tiles/)
- [Leaflet](https://leafletjs.com/) 1.9.4 및 [Pretendard](https://github.com/orioncactus/pretendard) 1.3.9. 저작권 고지는 각 라이선스 파일에 포함했습니다.

