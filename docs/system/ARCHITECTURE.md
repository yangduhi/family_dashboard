# ARCHITECTURE — family_dashboard

모듈 책임과 데이터 경계를 정의합니다. 제품 계약은 [PRD](../product/PRD.md), 재구현 명세는 [CLEAN_ROOM_SPEC](CLEAN_ROOM_SPEC.md), 기본 보드는 [FEAT-001](../features/FEAT-001-initial.md), 가족 준비물은 [FEAT-002](../features/FEAT-002-kidsnote-supplies.md), R6 두 루틴은 [FEAT-004](../features/FEAT-004-after-school-routine.md)를 따릅니다.

## 1. 모듈 경계
- **정적 PWA (`web/`)**: Vanilla HTML/CSS/ES Modules로 구성합니다. `assets.js`는 설정된 서울 지역의 `FIXED_LOCATION`과 내장 그림을 제공합니다. `media_store.js`는 테마·행동별 GIF/WebP와 ZIP 가져오기, 세션별 랜덤 선택을 담당합니다. 공개 기본 호칭은 `친구야`이며 사용자 호칭은 부모 설정에서 편집합니다.
- **로컬 미리보기 서버 (`src/app/server.py`)**: Python 표준 라이브러리로 정적 파일과 `/api/health`, 기존 `/api/state`, 별도 `/api/v2/state`를 제공합니다. `state_v2.py`는 v2 검증·serverRevision·원자 파일 저장을 담당합니다. 로컬 API는 정적 PWA 실행의 전제가 아닙니다.
- **상태 계약**: v1은 [dashboard_state.schema.json](../../contracts/api/dashboard_state.schema.json), v2는 [dashboard_state_v2.schema.json](../../contracts/api/dashboard_state_v2.schema.json)과 [dashboard_state_v2_write.schema.json](../../contracts/api/dashboard_state_v2_write.schema.json)을 사용합니다. v1/v2 파일과 요청을 분리합니다.
- **공개 배포**: [배포 워크플로](../../.github/workflows/deploy-pages.yml)의 `verify` 통과 후 정적 `web/`을 게시합니다. HTML·모듈·CSS·글꼴·효과음과 서비스 워커 버전의 일관성은 배포 검증 대상이며, CI 통과만으로 기존 설치의 갱신을 확정하지 않습니다.

## 2. 상태 저장과 업데이트
- R6 브라우저 설정·진행은 `family_dashboard_state_v2` IndexedDB의 단일 문서에서 날짜·루틴별로 관리합니다. `routines.js`·`routine_state.js`는 순수 상태, `routine_store.js`는 커밋·v1 원문 보존·revision 충돌·탭 알림을 담당합니다. 기존 v1 localStorage는 이전 원본으로 보존합니다. 날씨 캐시는 위치·서울 적용일·유효 시간을 대조합니다. 사용자 호칭은 기본값 변경으로 덮어쓰지 않습니다.
- `routine_media.js`는 등원 작업을 기존 `family_dashboard_media_v1`로 위임하고 하원 Blob을 `family_dashboard_media_v2`로 분리합니다. 모드별 설정과 24개 하원 그림 슬롯은 v2 상태에 연결합니다. `routine_settings.js`의 편집 탭은 아이 보드 모드와 독립적입니다.
- `after_school_view.js`는 행동 카드 상태·접근성 안내와 등원 복귀의 숨김 속성 복원을 담당합니다. 날씨는 하나의 `.weather-zone` DOM·공통 렌더러에서 모드별 자료를 선택합니다. `routine_weather.js`는 서울 D=오늘·T=내일과 목표 정각, 부분 누락·0·위치·캐시 시효·자정 응답을 처리합니다. 하원 대표 기온·상태와 미세먼지는 현재 서울 시각과 같은 T 정각(D19:30이면 T19:00), 시간별은 T09/12/15/18시, 등원·하원 체감·강수는 T09/16시, 기존 우측 `내일` 일별 아이콘·최저·최고도 실제 T입니다. 오늘·모레·다른 정각 대체를 허용하지 않습니다. 기상·대기질은 조회 시각과 TTL 3시간을 독립적으로 검증하며 한 API의 성공으로 다른 자료의 시효를 연장하지 않습니다. 조회 실패 시 해당 출처의 날짜·위치·정각이 맞는 유효한 저장 예보만 사용하고 없으면 해당 항목을 미확인으로 표시합니다. 서울 자정·위치 변경 뒤 늦은 응답을 폐기합니다. 날짜·정각·출처·각 조회 시각(KST)과 `저장된 예보`는 공통 카드의 `aria-description`·`title`에 제공하며 별도 하원 하단 출처 줄을 만들지 않습니다. 등원 화면·자료는 유지합니다. 상세는 [FEAT-004 §3.5](../features/FEAT-004-after-school-routine.md#35-내일-날씨)를 따릅니다. `local_state_sync.js`는 선택적 로컬 사본과 409 후 전송 중지를 관리하며 Blob·원문 백업·준비물 응답을 전송하지 않습니다.
- 공개 보드와 인증된 가족 보드는 별도 출처이므로 브라우저 저장소와 설치 아이콘도 다릅니다. 출처 전환과 동일 출처 업데이트를 구분합니다. 동일 출처 업데이트는 설정과 GIF를 보존해야 합니다.
- 로컬 서버의 `.local/dashboard_state.json`은 관제 원장인 `work/`·`evidence/`와 분리합니다.

## 3. 가족 준비물 경계
- 가족 셸의 `web/supplies.js`만 같은 출처의 가족 API를 조회합니다. 오른쪽 위 설정 아래 키즈노트 아이콘은 목록·조회 상태·로그인 안내를 열고, 표시할 항목이 있으면 강조합니다. 0건이어도 상태를 열 수 있습니다. 공개 Pages 셸은 준비물 API를 호출하지 않습니다.
- 준비물 결과는 화면 메모리에만 둡니다. 준비물 API와 로그인 응답은 서비스 워커와 브라우저 영속 캐시 대상에서 제외합니다. 정적 셸만 캐시합니다.
- 수집·분석·검토 DB는 비공개 백엔드가 담당합니다. 검토 DB 적재와 가족 API 게시를 구분하며, 원문·OCR 문장·아동 및 금융 식별정보를 공개 코드·문서·로그에 넣지 않습니다. 외부 분석은 별도로 승인된 비식별 범위에 한정합니다.
- 승인 범위의 본문 전체·원본 전체 프레임·적용 대상·날짜·정정·취소를 확인해야 당일 판정을 확정합니다. 자료 부족, 보호자 확인, 검증된 `EMPTY`는 서로 다른 근거입니다. 현재 운영 상태와 남은 검증은 [운영 종합](kidsnote-supplies-activation.md)에서 관리합니다.

## 4. R6 오프라인과 실행 근거

현행 `v43` SW 계약은 R6 모듈·CSS·`ready-3.wav`를 같은 필수 묶음에 넣고 모든 자산 응답 검증 뒤 캐시를 게시합니다. 낱말 그림도 CSS와 같은 버전을 사용합니다. 새 캐시 쓰기가 실패하면 쓰기 종료 후 해당 캐시를 제거합니다. 기존 출처·시작 주소·사용자 저장소를 유지합니다. [오프라인 시험](../../tests/test_after_school_offline.py)은 실제 이전 셸 입력 유무를 구분하고 영속 프로필의 브라우저 종료 후 두 모드 실행을 검사합니다. 계약 버전·구현 존재·실행 결과·실제 배포 리비전은 별도 근거입니다. 재현 진입점과 특정 후보·CI 실행에 근거를 연결하는 규칙은 [구현 인계서 §13.3](../product/AFTER-SCHOOL-IMPLEMENTATION.md#133-r6-구현과-재현-검증)을 따릅니다.


## 5. 저장 매체와 복구

| 매체 | 쓰기 범위와 복구 원칙 |
| --- | --- |
| localStorage | v1 상태·피드백·축하 날짜는 이전 원본으로 남긴다. 날씨와 대기질 예보는 개별 키를 사용한다. 예보 저장 실패 시 화면의 정상 응답은 유지한다. |
| IndexedDB 상태 | 버전 1의 `documents`에서 키로 단건 조회한다. `state`와 최초 백업은 같은 트랜잭션으로 쓴다. 날짜별 진행과 놀이 기록은 자동 만료하지 않는다. 충돌 시 재조회하며 실패한 입력을 재적용하지 않는다. |
| IndexedDB 미디어 | 등원과 하원의 DB를 분리한다. 선택한 테마와 행동 범위만 지운다. 기기 저장 한도에 도달하면 실패를 안내한다. 서버 사본은 미디어 풀을 포함하지 않는다. |
| Cache Storage | 같은 scope의 셸과 직전 판을 관리한다. HTML은 기본 주소로 캐시하고 SW 본체와 글꼴 고지는 배포물에만 둔다. 가족 API와 상태 API를 캐시하지 않는다. |
| 로컬 JSON | v1·v2는 별도 파일에 임시 쓰기 후 원자 교체한다. 손상된 원본은 보존하고 정상 사본으로 복구한 후 서버를 다시 시작한다. 동기화 충돌이나 전송 결과 불명은 부모가 현재 기기 사본 저장을 명시할 때만 재개한다. |
