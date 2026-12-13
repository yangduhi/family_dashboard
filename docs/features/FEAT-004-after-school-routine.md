---
feature_id: FEAT-004
title: 하원 정리 4단계와 기존 등원 기록 보존
status: R6 구현
depends_on:
  - "docs/features/FEAT-004-after-school-routine.md"
  - "docs/product/AFTER-SCHOOL-IMPLEMENTATION.md"
  - "docs/product/after-school-layout*"
  - "docs/product/PRD.md"
  - "docs/product/GALAXY_TAB_S7_GUIDE.md"
  - "docs/system/DESIGN.md"
  - "docs/system/ARCHITECTURE.md"
  - "docs/system/QUALITY.md"
  - "docs/system/DOCS.md"
  - "contracts/api/README.md"
  - "contracts/api/dashboard_state*.json"
  - "web/**"
  - "src/app/**"
  - "tests/**"
checks:
  - fullstack_smoke
api_endpoints:
  - "GET /api/health"
  - "GET /api/v2/state"
  - "POST /api/v2/state"
ui_flows:
  - after_school_cards_and_restore
  - independent_routine_settings
  - after_school_tomorrow_weather
  - offline_routine_restart
---

# FEAT-004 · 하원 정리 4단계

설계 기준일은 2026-12-01 KST다. 기존 등원 화면에서 부모가 하원을 선택하면 아이가 신발 정리 → 겉옷 정리 → 가방 정리 → 손 씻기를 진행한다. §2~10은 구현된 R6 기능 계약이다. 재현 가능한 시험과 실행 근거의 연결 규칙은 [구현 인계서 §13.3](../product/AFTER-SCHOOL-IMPLEMENTATION.md#133-r6-구현과-재현-검증)을 따른다. 최신 실행 결과는 Project Control의 특정 후보·파일 해시와 해당 CI 실행에 연결한다.

## 1. 현재 제품과 적용 경계

| 점검 영역 | R6 구현 | 보존·검증 경계 |
| --- | --- | --- |
| 화면 | `after_school_view.js`·`after_school.css`와 `routine_settings.js`·`routine_settings.css`가 기존 셸에 연결돼 있다. | 하원 카드 진행·등원 공통 배치의 내일 날씨·독립 설정 탭을 제공한다. A28의 등원 복귀 시 hidden·inert·aria-hidden 원상 복원 코드가 있다. |
| 진행 | `routine_state.js`가 KST 날짜·고정 행동·doneOrder를 처리한다. | 실제 마지막 완료를 취소하며 다른 모드·날짜 기록을 보존한다. |
| 저장·축하 | `routine_store.js`가 v2 상태·이전 원문·revision과 최초 피날레 사용을 트랜잭션으로 저장한다. | 커밋 성공 후 효과를 실행한다. 실패·충돌 검증은 실행 근거를 따로 확인한다. |
| 미디어 | `routine_media.js`가 등원 기존 DB와 하원 `family_dashboard_media_v2`를 분리한다. | Blob·업로드·삭제·선택은 루틴 범위로 제한한다. 설계 당시 DB 명칭은 §7.1에 남긴다. |
| 로컬 API | `server.py`·`state_v2.py`가 기존 v1과 별도 v2 GET/POST를 제공한다. | v1 부분 갱신·기존 파일과 v2 serverRevision·원자 저장 경계를 보존한다. |
| 셸·운영 | 현행 SW 템플릿 계약은 `v43`이며 새 모듈·CSS·`ready-3.wav`를 필수 자산에 포함한다. | T07 테스트는 새 자산 실패·동일 프로필 갱신·오프라인 재시작을 다룬다. 계약 버전과 실제 배포 리비전·실행 통과는 구분한다. |
| 준비물 | 금요일 20:00 KST에 다음 주로 넘어간다. 미완료 판정에서 미래 날짜에 확인된 안내가 없으면 ‘준비물 확인 중’을 사용한다. | 공개·인증 환경의 노출 조건과 주간 전환을 유지한다. `supplies` 응답은 v2 저장·미러 전송 대상에서 제외한다. |

현재 v1/v2 API 경계는 [API 계약](../../contracts/api/README.md), 기존 화면은 [기본 보드](FEAT-001-initial.md), 준비물 판정은 [준비물 기능](FEAT-002-kidsnote-supplies.md)을 따른다. [상태 스키마](../../contracts/api/dashboard_state_v2.schema.json)와 [쓰기 요청 스키마](../../contracts/api/dashboard_state_v2_write.schema.json)를 서버·브라우저가 사용한다. 이 기능의 `api_endpoints`에 v2 경로를 연결했다. 실행 영수증과 후보 적용성은 해당 Project Control 후보·파일 및 문서 해시와 CI 실행에 연결한다.

## 2. 요구 범위와 기본 결정

### 2.1 요구 추적표

| ID | 요구 | 성격 | 구현 책임 |
| --- | --- | --- | --- |
| H01 | 신발 → 겉옷 → 가방 → 손 씻기 4단계 | 사용자 고정 | T02·T05 |
| H02 | 등원과 같은 셸·네 행동 카드 배치(중앙 영역은 H16 적용) | 사용자 고정 | T05 |
| H03 | 짧은 제목과 현재 행동 안내 | 설계 기본값 | T05 |
| H04 | 겉옷만 부모 설정에서 생략·복구 | 설계 기본값 | T02·T05 |
| H05 | 등원·하원 진행·취소·초기화 분리 | 필수 구현 조건 | T02·T03 |
| H06 | 기존 설정·그림·등원 자료 보존 | 필수 구현 조건 | T03·T04 |
| H07 | 기존 도장·홀드·소리·움직임 설정 유지 | 필수 구현 조건 | T05 |
| H08 | 부모 설정에서 모드 선택, 같은 날 선택 복원 | 설계 기본값 | T03·T05 |
| H09 | 서울 날짜와 열린 실행의 날짜 경계 정의 | 필수 구현 조건 | T02·T03 |
| H10 | 오프라인·기존 설치 업데이트 보존 | 필수 구현 조건 | T07 |
| H11 | v1 API 보존, v2 별도 계약 | 기존 기능 호환 | T06 |
| H12 | 최신 후보·검토 문서 해시·관제 이력 연결 | 프로젝트 규칙 | T01·T07 |
| H13 | 기존 6테마별로 네 행동 그림의 등록·교체·해제 | 사용자 고정 | T03·T04·T06 |
| H14 | 목적지 없이 행동별 현재·대기·완료·생략 표시 | 사용자 고정 | T02·T05 |
| H15 | 하원 카드의 모든 값은 서울 T=내일: 대표 기온·상태·미세먼지 T 동일 정각, 시간별 T09/12/15/18, 체감·강수 T09/16, 우측 일별도 T | 사용자 고정 | T05·T07 |
| H16 | 가운데 패널과 시계 옆 행동·개수 문구 제거, 행동 카드로 진행 전달 | 사용자 고정 | T05 |
| H17 | 부모 설정 상단 등원·하원 탭과 모드별 독립 설정 | 사용자 고정 | T03·T04·T05·T06 |

### 2.2 행동 완료의 범위

| 키 | 순서 | 완료로 볼 행동 |
| --- | --- | --- |
| shoes_away | 1 | 신발 두 짝을 벗고 정한 위치에 가지런히 놓는다. |
| outerwear_away | 2 | 겉옷을 아이가 사용할 수 있는 정한 위치에 둔다. |
| bag_away | 3 | 가방을 정한 위치에 둔다. |
| wash_hands | 4 | 손 씻기를 마친다. |

가방 내용물 비우기는 확정 요구가 아니다. 기본 버전에는 물병·수건·젖은 옷을 모두 꺼내는 하위 과제를 넣지 않는다. 앱은 실제 행동을 감지하지 않으며, 아이나 보호자가 행동 후 완료 버튼을 누른다.

### 2.3 이번 버전에 넣지 않는 기능

자동 시각 전환, 위치·실제 하원 기록 감지, 잠자리 루틴, 가변 카드 수, 행동 편집·순서 변경, 다른 행동의 생략, 아이용 생략 버튼, 새로운 하단 정보 영역, 하원 카운트다운, 새 키즈노트 수집·준비물 API, 다중 기기 상태 병합을 추가하지 않는다.

## 3. 화면 상세 계약

[가로 설계 시안](../product/after-school-layout.png) · [세로 설계 시안](../product/after-school-layout-portrait.png) · [측정표](../product/after-school-layout.md). 시안은 2026-12-01의 합성 설계 이력이다. 당시의 날씨 가로폭 확장·세로 시계 옆 배치와 수치는 2026-12-02의 등원 공통 날씨 배치 계약과 충돌하므로 현재 배치의 기준으로 사용하지 않는다. 원본 PNG와 측정 수치는 보존한다.

### 3.1 헤더와 행동 카드

하원에서는 헤더와 네 행동 카드 사이에 숫자·낱말 한 줄을 놓는다. 등원 진행 줄은 하원에서 숨긴다. 날씨는 등원의 기본 헤더 배치를 공유한다. 가로에서는 최대 630 CSS px로 오른쪽 정렬한다. 화면 폭이 840 CSS px 이하이면 시계 아래의 다음 행으로 이동한다. 아이는 행동 그림·도장·현재 강조로 다음 행동을 확인한다. 행동 이름은 카드 및 완료·취소 버튼의 접근성 이름으로 제공한다.

| 요소 | 하원 설계 |
| --- | --- |
| .header-band / #clock-home | 기존 시계와 확대 조작 유지. 날씨는 등원과 같은 헤더 배치와 반응형 전환 사용 |
| .weather-zone | 등원·하원이 하나의 DOM·렌더러를 공유한다. 최대 630 CSS px·오른쪽 정렬, 화면 폭 840 CSS px 이하에서는 시계 아래 행. 하원은 T 대표 기온·상태·미세먼지 / T09·12·15·18시 / 우측 T 일별과 하단 T09·16시 체감·강수. 날짜·시각·출처는 공통 카드 보조 설명. §3.5 적용 |
| #parent-lock-btn, #supplies-button | 기존 위치 및 노출 조건 유지 |
| .progress-band | 기존 등원 진행 줄은 하원의 레이아웃과 접근성 트리에서 제외 |
| #after-school-play | 숫자 두 장과 같은 테마의 그림·낱말 네 장. 일반 높이에서 최소 104 CSS px, 낮은 화면에서 최소 88 CSS px. 화면 폭 640 CSS px 이하에서는 숫자 두 장과 낱말 네 장을 각각 한 줄에 놓고 최소 176 CSS px를 확보 |
| 접근성 상태 안내 | 화면에 별도 자리를 차지하지 않는 live 영역에서 현재 행동과 실제 완료·생략 수를 알림. 저장 실패·충돌은 해당 카드나 열린 설정 패널에 일시 표시 |
| #cards-grid | 놀이 줄 아래. 가로 4열·세로 2열, 카드 안에 그림·상태·도장·조작 통합 |
| 등원 전환 | 기존 등원 진행 줄과 카운트다운·트랙을 원래 위치에 복원 |

A01은 좌우 여백·카드 열과 폭·터치 크기를 비교한다. A25·A30은 가로·세로 화면에서 놀이 줄, 행동 그림, 52 CSS px 완료 버튼의 배치와 터치 조작을 확인한다.

기존 CSS 기준은 4열 repeat(4, minmax(0, 1fr)), 간격 clamp(10px, 1.4dvw, 18px), 제목 clamp(20px, 2.8dvh, 28px), 완료 버튼 높이 52px이다. 하원 문구를 맞추기 위해 이 값을 별도로 줄이지 않는다.

서울 날짜마다 1~5와 6~10에서 목표를 하나씩 선택한다. 두 카드는 채운 수를 독립적으로 저장하며 같은 날 다시 열면 해당 진행에서 이어간다. 서울 자정에는 다음 놀이 조합을 표시하고 기존 하원 루틴은 그 루틴의 날짜 계약을 따른다.

낱말은 첨부 한글나라 교재의 사물과 동식물 어휘 14단원 80개를 사용한다. 한 단원에서 하루 네 카드를 보여 주며 각 카드에 낱말 하나와 그림 하나를 놓는다. 3일마다 02·03·04·05·08·09·10·11호 복습 단원을 2일, 14·15·16·17·20·21호 단원을 1일 배정한다. 각 범위에서 단원은 날짜 기준으로 섞어 순환한다. 여섯 낱말이 있는 단원은 돌아올 때 시작 위치를 바꿔 모든 낱말을 노출한다. 첨부 교재에 표시된 동그라미를 복습 우선순위에만 반영한다. 치마·수건·치약·냉장고·다리미·타조 삽화는 오프라인 셸에 포함한다.

낱말 카드를 누르면 반짝임과 짧은 효과음에 이어 해당 낱말을 읽는다. 80개 음성은 Qwen3-TTS-12Hz-1.7B-CustomVoice의 한국어 Sohee 음성으로 미리 합성한다. 아이가 한 낱말에 집중할 수 있도록 짧고 밝은 톤을 사용한다. 모델은 Apache-2.0이며 버전은 `web/word-voice.js`에 기록한다. 앱은 설치 캐시에 포함된 음성 파일에서 필요한 낱말 구간을 재생한다. 새 카드를 누르거나 소리를 끄거나 화면을 나가면 이전 음성을 멈춘다.

탭 한 번에 테마 메인색 도형 하나와 짧은 음이 나온다. 왼쪽에 큰 숫자, 오른쪽에 간격을 둔 도형을 같은 높이로 배치한다. 도형 묶음은 오른쪽 칸의 중앙에서 숫자 쪽으로 2~6 CSS px 당긴다. 원·세모·네모·별·하트·다이아몬드를 서울 날짜별로 섞어 고른다. 두 카드는 그날 같은 도형을 사용한다. 마지막 도형에 최대 430ms의 완주음과 숫자 강조를 적용한다. 숫자 카드를 1초간 누르면 별도의 효과음과 함께 해당 카드를 초기화한다. 손을 뗄 때 도형을 다시 채우지 않는다. 낱말 카드에는 그림과 Pretendard 낱말만 표시한다. 낱말 탭은 그림을 흔들고 별과 전용 효과음을 한 번 재생한다. 하원의 소리 설정과 시스템 및 하원 동작 줄이기 설정을 따른다. 놀이 상태는 기존 IndexedDB의 별도 레코드에 저장하며 도장·피날레·서버 사본과 독립적이다.

### 3.2 표시 문구

| 위치 | 정확한 문자열 |
| --- | --- |
| 신발 카드 제목 / 접근성 안내 | 신발 정리 / 신발을 벗고 가지런히 놓아요 |
| 겉옷 카드 제목 / 접근성 안내 | 겉옷 정리 / 겉옷을 정리해요 |
| 가방 카드 제목 / 접근성 안내 | 가방 정리 / 가방을 정리해요 |
| 손 카드 제목 / 접근성 안내 | 손 씻기 / 손을 깨끗이 씻어요 |
| 현재 카드 보조 문구 | 지금 |
| 완료 버튼 | 기존 👆 완료! 도장 찍기 |
| 취소 버튼 | 기존 ↩ 도장 취소 (1.5초 꾹) |
| 취소 홀드 중 | 기존 취소하는 중... 계속 꾹! |
| 대기 카드 | 기존 순서 기다리는 중 |
| 생략 카드 | 오늘은 생략 |
| 전체 완료 접근성 안내 | 정리 끝! 이제 편하게 놀아요 |
| 저장 실패 안내 | 저장하지 못했어요. 한 번 더 눌러 주세요. |
| 다른 탭 변경으로 입력 거절 | 진행을 새로 불러왔어요. 다시 눌러 주세요. |

하원 접근성 안내는 완전한 문장을 사용한다. 등원의 호칭 템플릿에 카드 제목을 끼워 넣지 않는다. 긴 설명이나 완료 확인 팝업을 추가하지 않는다.

### 3.3 카드 상태

기존 .step-card와 하위 .step-card-head, .step-art-wrap, .step-art, .stamp-overlay, .stamp-badge-inner, .step-title, .step-action-slot 구조를 유지한다.

| 상태 | 표시 | 가능한 아이 조작 |
| --- | --- | --- |
| 현재 pending | 기존 is-active, aria-current="step", 현재 행동 그림 | 완료 버튼 짧은 탭 |
| 뒤의 pending | 기존 is-locked, 정지 그림 | 없음 |
| done | 기존 is-done, 도장, 정지 그림 | 실제 마지막 완료에만 홀드 취소 |
| skipped | 신규 is-skipped, 순서 번호, 오늘은 생략, 정지 그림 | 없음 |

생략 상태에는 ✓나 완료 도장을 표시하지 않는다. 신규 제안 속성은 #dashboard-shell[data-routine-id], 카드의 data-step-id와 data-step-state다. 저장·취소·미디어 식별에 nth-child()를 사용하지 않는다.

네 행동 카드가 진행 표시다. 저장된 각 행동 상태에서 완료 도장과 체크, 현재 카드의 테두리·‘지금’, 대기 카드의 ‘순서 기다리는 중’, 겉옷 생략 시 대시·‘오늘은 생략’을 그린다. 겉옷 복구로 생긴 중간 미완료도 그대로 표현한다. 현재 카드에만 aria-current="step"을 주고 카드 제목과 상태를 함께 읽도록 한다. 완료 버튼·홀드 취소 외에 상태를 누르는 별도 조작을 만들지 않는다. 화면에 별도 개수 표시는 두지 않는다. 화면 읽기 도구에는 행동 변화가 커밋된 뒤 실제 완료·생략 수를 한 번 안내한다. 시계 tick·화면 복귀로 상태를 반복 낭독하지 않는다.

### 3.4 부모 설정의 등원·하원 탭

잠금 해제 후 대화상자 맨 위에 ‘등원 | 하원’ 두 탭을 둔다. 처음 열 때는 아이가 보던 모드의 탭을 선택한다. 보이는 한 패널에만 입력·초점·스크롤이 들어간다. tablist/tab/tabpanel을 연결하고 선택 탭에 aria-selected를 적용한다. 좌우 방향키·Home·End로 탭을 옮기고 Tab으로 활성 패널에 진입한다. 탭 탐색은 설정 대상만 변경한다. 부모가 ‘이 모드 열기’를 누르면 선택을 저장해 아이 화면으로 돌아간다. 닫기·Escape는 기존 아이 화면과 잠금 버튼 포커스를 복원한다. 설정 저장 실패 시 변경 완료로 표시하지 않는다.

| 등원 탭 | 하원 탭 |
| --- | --- |
| 등원용 테마·호칭·효과음·징글·움직임 감소·마스코트·도장 | 하원용 테마·호칭·효과음·징글·움직임 감소·마스코트·도장 |
| 기관명·준비 시작·출발 시각과 네 등원 그림·모음 | 신발·겉옷·가방·손 그림과 모음, 겉옷 생략·다시 하기 |
| 명시한 등원 실행의 마지막 도장 취소·초기화 | 명시한 하원 실행의 마지막 도장 취소·초기화 |

각 탭은 기존 여섯 테마 선택기를 한 번만 표시한다. 하원 그림에는 선택한 테마·행동, 실제 표시 출처, 등록·교체·해제·모음 조작을 표시한다. 고정 위치의 날씨 출처와 서버 사본 상태처럼 기기 전체에 적용되는 읽기 정보는 모드별 설정값으로 복제하지 않는다. 두 모드의 설정 양식을 한 화면에 펼치지 않는다.

설정 쓰기는 모달의 editorRoutineId에 연결한다. 저장 명령에는 이 값에서 만든 명시적 대상 context를 전달한다. 비활성 모드의 쓰기나 늦은 응답은 현재 아이 보드의 테마·소리·진행을 바꾸지 않는다. 이미지 읽기가 늦게 끝나도 시작한 모드·테마·행동에만 반영한다. 기록 취소·초기화·생략 전에 대상 날짜와 모드를 표시한다. 현재 아이 모드와 같은 탭이면 열린 실행 날짜, 다른 탭이면 현재 서울 날짜의 해당 모드 기록을 사용한다. 완료된 겉옷은 생략할 수 없다. 초기화 후에도 설정과 최초 피날레 기록은 유지한다.

### 3.5 내일 날씨

서울 기준 D=오늘, T=내일로 정한다. 금요일의 T는 토요일이며 주말을 건너뛰지 않는다. 과거 날짜의 하원 루틴을 열어 두어도 날씨 목표는 현재 서울 날짜에서 계산한다. 하원 카드의 모든 기온·상태·대기질·시간대·일별 값은 T만 사용한다. 오늘이나 모레로 대체하지 않는다. 시계와 등원 화면·자료 선택은 그대로 유지한다.

| 공통 카드 항목 | 하원 자료 선택 |
| --- | --- |
| 대표 기온·상태 | 현재 서울 시각에서 분·초를 버린 정각과 같은 T 정각의 `temperature_2m`·날씨 코드. D19:30이면 T19:00이며 일별 코드나 현재 관측으로 대신하지 않는다. |
| 미세먼지 | 같은 T 정각의 대기질 시간별 PM10·PM2.5 예보. 오늘 current나 다른 정각으로 대체하지 않는다. |
| 시간별 기온 | T09·12·15·18시의 네 칸. |
| 하단 등원·하원 | T09시·T16시의 체감온도와 강수확률. 제목·열·물방울·퍼센트는 등원과 같은 표시를 사용한다. |
| 기존 우측 `내일` | 실제 T의 `daily.time` 행에서 일별 아이콘·최저·최고를 읽는다. T를 기준으로 다시 내일을 계산해 모레를 표시하지 않는다. |

하나의 `.weather-zone` DOM과 공통 렌더러에서 모드별 자료만 선택한다. 별도 하원 전용 카드나 렌더러를 만들지 않는다. 최대 630 CSS px·오른쪽 정렬, 화면 폭 840 CSS px 이하의 시계 아래 행과 570 CSS px 이하의 시간별 다음 행 배치를 유지한다. 날짜·대표 정각·09/16시 적용 시각·출처·기상/대기질 각각의 조회 시각(KST)은 공통 카드의 `aria-description`과 `title`에 보조 설명으로 제공한다. 저장 자료를 사용한 출처에는 `저장된 예보`를 밝힌다. 별도 하원 하단 출처 줄을 추가하지 않는다.

기상 요청은 기존 `timezone=Asia/Seoul&forecast_days=2` 범위에서 T를 찾는다. 대기질도 T를 포함한 시간별 응답의 서울 날짜·정각을 대조한다. 기존 오늘용 `forecastSnapshot().hourly`를 하원 자료로 복사하지 않는다. 일별과 시간별, 기상과 대기질은 독립적으로 파싱한다. 일별 행이 없어도 검증한 시간별 값은 보존한다. 누락·비수치·미지원 상태 코드는 해당 항목만 미확인으로 표시한다. 0°C·강수확률 0%·대기질 0은 유효하다. 강수확률은 0~100% 범위만 허용한다. 최저가 최고보다 크면 양쪽을 미확인 처리한다. 빠진 정각을 인접 시간이나 다른 날짜로 채우지 않는다.

기상과 대기질은 각 조회 시각과 TTL 3시간을 독립적으로 유지한다. 고정 위치 식별자·목표 날짜·목표 정각이 일치하고 해당 자료의 조회 후 0~3시간인 저장 자료만 사용한다. 3시간 경계는 허용하며 경계 초과·미래 조회 시각·다른 위치·날짜는 거부한다. 한 API의 조회 성공·실패가 다른 자료의 조회 시각이나 TTL을 바꾸지 않는다. 저장 자료의 목표 정각을 재검증하며 과거 형식에 필요한 필드가 없으면 해당 항목만 미확인이다. 기상 또는 대기질 조회가 실패하면 그 출처의 유효한 저장 자료만 사용하고, 없으면 그 출처의 항목을 미확인으로 표시한다. 다른 API의 성공 자료는 유지한다. 저장된 부분 예보도 같은 원칙을 적용한다.

모드 전환은 진행 중인 동일 요청을 공유한다. 매 정각에 대표 정각을 재계산하고 저장된 시간별 자료에서도 정확한 목표 행을 고른다. 서울 자정·위치 변경 시 D/T와 목표를 재계산하며 이전 날짜·위치의 늦은 응답을 폐기한다. 이전 요청이 끝나면 새 목표를 한 번 조회한다. 유효한 자료가 없는 항목은 ‘미확인’ 또는 ‘예보 확인 불가’로 표시하고 요청 중에는 ‘예보 확인 중’을 표시할 수 있다. 기상·대기질 예보는 전용 날씨 캐시에만 저장하며 루틴 진행·설정·사본 API에 섞지 않는다. 회귀 진입점은 [날씨 단위 시험](../../tests/test_after_school_weather.py)과 [브라우저 시험 파일](../../tests/test_after_school_browser.py)이다.

**설계 시 API 확인.** 2026-12-01 KST에 공개 서울 대표 좌표(37.57, 126.98)로 Open-Meteo의 `/v1/forecast`를 조회했다. HTTP 200, `Asia/Seoul`, 일별 날짜 12월 1일·2일, 12월 2일 기준 네 정각 행과 단위 °C를 확인했다. 이는 공급 응답 형식의 확인이다. 구현 후 A29에서 브라우저의 표시·캐시·자정 전환을 별도로 검증한다. [Open-Meteo 예보 API](https://open-meteo.com/en/docs)

## 4. 상태 전환과 입력 규칙

### 4.1 계산 규칙

1. activeStepId: 고정 행동 배열에서 가장 앞선 pending.
2. lastDoneStepId: doneOrder의 마지막 항목.
3. doneCount: done 상태 수.
4. skippedCount: skipped 상태 수. 0 또는 1.
5. isComplete: pending이 없고 처리 수가 4.

위 계산값은 별도로 저장하지 않는다. 완료 순서와 카드 위치는 다른 개념이다.

### 4.2 명령 계약

| 명령 | 허용 조건 | 상태 변경 | 효과 |
| --- | --- | --- | --- |
| complete(stepId) | stepId가 현재 active이며 최신 revision | pending→done, doneOrder 끝에 추가 | 해당 도장. 종료 전이라면 다음 단계 강조 |
| undo(expectedStepId) | expectedStepId가 실제 마지막 done, 최신 revision | done→pending, doneOrder 마지막 제거 | 예약 효과 중단, 해당 도장 취소 |
| setCoatSkipped(true) | 하원 겉옷 pending, 부모 영역 | 겉옷→skipped | 도장·완료 축하 없음 |
| setCoatSkipped(false) | 하원 겉옷 skipped, 부모 영역 | 겉옷→pending, 다른 완료 유지 | 진행 중 효과 중단, 첫 pending 활성 |
| resetRoutine | 부모 영역, 현재 실행 명시 | 해당 실행 4개 pending, doneOrder 비움 | 소리·움직임 중단 |
| selectRoutine | 부모 영역, routineId 유효 | 해당 날짜의 마지막 선택 저장 | 렌더링만, 축하 없음 |

finaleClaimed는 undo·생략 복구·reset으로 지우지 않는다. 잘못된 단계, 잘못된 routineId, 다른 행동의 skipped, 중복 doneOrder는 거절한다. 거절한 명령은 상태와 revision을 바꾸지 않는다.

### 4.3 취소와 생략 복구의 필수 예시

[완료, 생략, 완료, 완료]에서 겉옷을 복구하면 [완료, 미완료, 완료, 완료]가 된다. 겉옷을 완료하면 doneOrder의 마지막은 겉옷이다. 이 상태에서 취소하면 겉옷만 미완료가 된다.

반면 겉옷을 복구한 직후 손 씻기 도장을 취소하면 겉옷과 손 씻기가 모두 미완료다. 활성 단계는 앞선 겉옷이고, 이를 손 씻기로 강제로 바꾸면 안 된다.

### 4.4 제스처와 비동기 저장

- 기존 320ms 연속 입력 방지를 유지한다. 저장 중에도 두 번째 완료 입력을 받지 않는다.
- 포인터의 짧은 탭은 pointerdown과 click의 포인터가 일치할 때만 처리한다. 비주 포인터와 취소된 입력은 제외한다. 기존 키보드·보조기술의 pointerType 없는 유효 click은 별도 경로로 유지한다.
- 1,500ms 홀드 종료 시 대상 stepId와 revision을 다시 검사한다. 1,499ms 이하는 취소하지 않는다.
- pointerup은 진행 중 홀드 타이머를 종료한다. 정상적인 pointerdown→pointerup→click 흐름의 탭 토큰은 click에서 소비할 때까지 유지한다. pointercancel·영역 이탈·창 숨김·모드 전환·모달 진입·날짜 경계에서는 홀드와 탭 토큰을 모두 취소한다.
- 렌더링으로 버튼이 바뀌어도 이전 손가락의 해제가 새 버튼을 누르지 않게 한다.
- IndexedDB 커밋 전에는 완료 도장과 성공 소리를 확정하지 않는다. 저장 실패 시 기존 상태를 유지하고 §3.2 문구를 표시한다.
- 소리 재생을 위한 AudioContext의 무음 해제는 사용자 제스처 안에서 먼저 할 수 있다. 실제 음원 재생은 저장 성공 뒤에만 한다.
- 동일 출처의 다른 탭이 먼저 기록했다면 최신 상태를 읽고 해당 입력을 종료한다. 같은 탭 입력을 새 상태에 자동 재적용하지 않는다.

## 5. 데이터 계약

아래는 R6 데이터·함수 계약이다. 실제 진입점은 `routines.js`, `routine_state.js`, `routine_store.js`와 대조한다. 설명용 타입 표기는 TypeScript 도입을 요구하지 않는다.

### 5.1 루틴 정의

```
const MORNING_STEP_IDS = ["step1", "step2", "step3", "step4"];
const AFTER_SCHOOL_STEP_IDS = [
  "shoes_away", "outerwear_away", "bag_away", "wash_hands"
];
```

web/routines.js는 두 루틴의 label, 고정 steps, shortTitle, instruction, completionText와 등원 전용 goalKind를 내보낸다. 등원 문구·순서·출발 의미는 현재 동작과 동일하게 유지한다.

### 5.2 상태 문서

새 DB는 family_dashboard_state_v2, DB 버전은 1, object store는 documents다. state 키에 상태 문서 한 개, legacy-v1-backup 키에 이전 원문을 보관한다. 완전한 첫 실행에서만 기본 상태와 bootstrap-meta의 초기화 소유 토큰을 같은 트랜잭션에 생성한다. 이 토큰은 §9.3의 늦은 서버 초기 복원 판단에만 사용한다. 스키마 버전 2와 IndexedDB 자체 버전 1은 서로 다른 값이다.

상태 문서의 최상위 필드는 다음과 같다.

| 필드 | 형식·의미 |
| --- | --- |
| schemaVersion, revision, legacyV1Imported | 버전, 전역 변경 번호, v1 이전 여부 |
| preferences | 기존 theme, childName, schoolLabel, departureTime, prepStartTime, location, soundEnabled, ttsEnabled, customImages. location과 customImages는 기존 객체 형식 |
| feedback | finalJingle과 reduceMotion boolean |
| afterSchoolSettings | 선택 필드. 하원 theme·childName·soundEnabled·ttsEnabled·feedback·customImages. customImages는 마스코트/도장 키만 사용 |
| afterSchoolImages | 기존 공통 고정 그림. 행동 4개의 data URL 또는 null |
| afterSchoolImagesByTheme | 선택 필드. 테마별 행동 그림. 사용한 키만 포함하며 값은 공통 그림과 같은 형식 |
| days | 날짜별 마지막 선택과 두 루틴의 진행 |

아래 JSON은 진행부 발췌다. 전체 API payload 예시가 아니며, 전체 문서는 위의 preferences를 포함한다. 개인 고정 그림과 위치 값은 예시에 넣지 않았다.

```
{
  "schemaVersion": 2,
  "revision": 4,
  "legacyV1Imported": true,
  "feedback": { "finalJingle": true, "reduceMotion": false },
  "afterSchoolImages": {
    "shoes_away": null,
    "outerwear_away": null,
    "bag_away": null,
    "wash_hands": null
  },
  "afterSchoolImagesByTheme": { "tayo": { "bag_away": null } },
  "days": {
    "2026-12-01": {
      "lastSelectedRoutineId": "after_school",
      "morning": {
        "steps": { "step1": "pending", "step2": "pending", "step3": "pending", "step4": "pending" },
        "doneOrder": [],
        "finaleClaimed": false,
        "mediaSelectionByTheme": {}
      },
      "after_school": {
        "steps": { "shoes_away": "done", "outerwear_away": "skipped", "bag_away": "pending", "wash_hands": "pending" },
        "doneOrder": ["shoes_away"],
        "finaleClaimed": false,
        "mediaSelectionByTheme": {}
      }
    }
  }
}
```

등원은 기존 preferences와 feedback을 사용한다. 하원 설정은 afterSchoolSettings에 별도 저장한다. 이전 v2에 이 객체가 없으면 변경 전의 테마·호칭·효과 설정과 허용된 마스코트/도장만 읽는다. 어느 탭이든 첫 설정 변경 전에 같은 트랜잭션에서 하원 초기값을 먼저 확정한다. 트랜잭션 안에서 최신 revision과 해당 필드의 부재를 재확인한다. 변경 전 v2 원문은 documents의 별도 로컬 키 pre-r5-state-backup에 한 번만 보존한다. 기존 legacy-v1-backup은 보존하고 두 백업 모두 사본 API에서 제외한다. 스냅샷·하원 설정·요청 변경은 함께 성공하거나 함께 취소한다. 두 탭 경합·중단 후 재시도에도 초기 복사는 한 번이다. 필드가 있으나 손상됐으면 원문을 보존하고 복구 안내를 표시한다. 등원 값을 바꾼 뒤 하원에 뒤늦게 복사하지 않는다. 이후 한 모드의 변경·삭제를 다른 모드에서 읽지 않는다. v1 이관과 새 상태 생성도 이 분리를 적용한다. ttsEnabled는 기존 호환값으로만 분리 보존한다. 새 음성 읽기 설정은 추가하지 않는다. 시스템의 움직임 감소 선호는 두 모드 모두 존중한다.

preferences는 기존 설정 필드의 이름과 의미를 유지한다. stepsCompleted와 lastStampedDate는 새 preferences에 넣지 않는다. 기존 customImages.step1~step4는 등원 전용이다. 하원은 선택한 테마·행동 고정값이 없으면 afterSchoolImages의 해당 공통 그림을 사용한다. 이전 공통 그림을 테마마다 복사하지 않는다. 공통·테마별 마스코트와 도장 우선순위는 그대로다.

각 days 키는 유효한 YYYY-MM-DD 서울 날짜다. 해당 날짜의 두 루틴은 함께 생성한다. 오래된 실행은 이번 버전에서 자동 삭제하지 않는다. 과거 기록 조회 UI나 통계 기능은 만들지 않는다.

### 5.3 불변식

- schemaVersion은 2다. revision은 0 이상의 안전한 정수다.
- morning은 정확히 step1~step4, after_school은 정확히 정의된 의미 키 4개만 허용한다.
- 상태 enum은 pending, done, skipped다. skipped는 하원 겉옷만 허용한다.
- doneOrder에는 done 상태의 키가 정확히 한 번씩만 들어간다. 집합이 일치해야 한다.
- mediaSelectionByTheme의 값은 stepId→저장 레코드 ID 또는 null이다. Blob·object URL을 넣지 않는다.
- 숫자·문자열을 boolean으로 임의 변환해 진행을 완료 처리하지 않는다.
- 잘못된 v2 원문을 발견하면 보존하고 복구가 필요하다고 표시한다. 조용히 빈 상태로 저장하지 않는다.
- 포인터, 홀드 시각, 오디오 노드, 효과 타이머, 현재 탭의 화면 context는 영속 상태 밖에 둔다.

### 5.4 함수 인터페이스

| 파일 | 제안 인터페이스 | 역할 |
| --- | --- | --- |
| web/routines.js | getRoutine(routineId) | 고정 루틴 정의 반환 |
| web/routine_state.js | seoulDateKey(now) | 서울 날짜 문자열 반환 |
| web/routine_state.js | getRunView(document, context) | active·lastDone·완료/생략 수·완료 여부 계산 |
| web/routine_state.js | reduceRoutineCommand(document, command) | 검증한 새 문서와 효과 계획 반환. I/O 없음 |
| web/routine_state.js | migrateLegacyV1(rawState, rawFeedback, celebrationDay, today) | 초기화 전 v1 원문을 v2로 변환 |
| web/routine_store.js | bootstrapDashboard(now) | 상태 준비, 오늘의 선택과 context 반환 |
| web/routine_store.js | commitCommand(command) | 트랜잭션 안에서 revision 검사 후 커밋 |
| web/routine_store.js | subscribeToState(onChange) | 다른 탭 갱신 알림. 새 효과를 만들지 않음 |
| web/routine_media.js | loadRoutineMedia({routineId, themeId}) | 해당 루틴과 테마의 4개 미디어 풀 |
| web/routine_media.js | putRoutineMedia(input) | 범위를 명시한 등록 |
| web/routine_media.js | clearRoutineMedia({routineId, themeId, stepId}) | 지정 행동만 삭제. stepId 생략 시 해당 루틴·테마만 삭제 |
| web/local_state_sync.js | bootstrapLocalMirror() / mirrorLatest(document) | 선택적 로컬 Python 서버 사본 |

```
RunContext = { dateKey: string, routineId: "morning" | "after_school" }

Command = {
  context: RunContext,
  expectedRevision: number,
  type: "complete" | "undo" | "setCoatSkipped" | "resetRoutine"
        | "selectRoutine" | "updatePreferences" | "setMediaSelection",
  payload: 명령별로 검증하는 객체
}

CommitResult = {
  document: StateV2,
  effects: {
    stampStepId: string | null,
    undoStepId: string | null,
    completionStepIds: string[],
    playFinale: boolean
  }
}
```

명령별 payload는 complete={stepId}, undo={expectedStepId}, setCoatSkipped={skipped:boolean}, resetRoutine={}, selectRoutine={}, updatePreferences={preferencesPatch,feedbackPatch,afterSchoolImagesPatch}, setMediaSelection={themeId,selection}다. 미사용 patch는 빈 객체로 보낸다. 명령에 없는 필드는 거절한다. 편집 routineId에 따라 탭별 허용 필드를 검사한다. 등원에서 하원 전용 그림 patch, 하원에서 출발 시간·등원 그림 patch를 거절한다. 하원 설정의 부분 입력은 같은 트랜잭션에서 afterSchoolSettings에만 병합한다. updatePreferences의 선택적 afterSchoolThemeImagePatch={themeId,stepId,value}로 고정 그림 한 건을 변경한다. 공통 그림 변경과 테마 그림 변경을 한 명령에 함께 넣으면 거절한다. 미지정은 보존이며 value=null은 그 테마·행동의 재정의 해제다. 최신 revision에서 한 슬롯만 병합한다.

selectRoutine의 context는 선택 순간의 서울 날짜와 목표 routineId로 만든다. 나머지 명령은 열린 context를 사용한다. 대상 날짜 생성과 마지막 선택 저장을 같은 트랜잭션에서 처리하고 성공한 뒤 현재 탭의 context를 바꾼다.

명령 거절은 INVALID_COMMAND, 저장 충돌은 REVISION_CONFLICT, 저장 실패는 STORAGE_WRITE_FAILED 코드의 오류로 반환한다. 이때 성공 효과를 반환하지 않는다. 기존 v2 원문 손상은 INVALID_STORED_STATE로 구분한다.

## 6. 저장·날짜·초기화

### 6.1 트랜잭션과 충돌

commitCommand는 하나의 documents readwrite 트랜잭션에서 최신 문서를 읽고 expectedRevision을 비교한다. 순수 reducer를 실행한 뒤 revision을 1 증가시켜 저장한다. 최초 전체 완료의 finaleClaimed 변경도 같은 문서에 쓴다.

트랜잭션 oncomplete 이후에만 화면과 성공 효과를 확정한다. 읽기·쓰기 사이에 네트워크나 임의 비동기 작업을 끼워 트랜잭션이 닫히게 하지 않는다. BroadcastChannel은 변경 알림으로만 사용한다. 없어도 커밋의 revision 비교는 동작해야 한다.

탭 알림을 받으면 최신 커밋을 다시 읽는다. 알림을 지원하지 않는 환경은 포커스 복귀 시 다시 읽고 모든 쓰기에서 revision을 검사한다. 전송받은 상태로 화면을 갱신할 때 현재 탭의 RunContext를 유지한다. 알림은 오래된 포인터·홀드를 취소한다. 실패·충돌 때 효과 계획은 폐기한다.

### 6.2 시작과 날짜 경계

| 상황 | 실행 규칙 |
| --- | --- |
| 같은 날 새 문서 시작·새로고침 | 그 날짜의 lastSelectedRoutineId와 저장 진행 복원 |
| 새 날짜의 첫 시작 | 새 날짜를 만들고 morning 기본 선택 |
| 부모가 ‘이 모드 열기’를 선택 | 선택 순간의 서울 날짜로 해당 루틴 열기. 기존 날짜의 기록은 보존 |
| 열린 문서에서 자정 통과 | 기존 context 날짜 유지. 진행 초기화 없음. 진행 중 제스처·효과 취소 |
| 화면을 숨겼다가 같은 문서로 복귀 | 기존 context 유지. 시계·날씨는 현재 시각으로 갱신 |
| 과거 날짜 실행에서 초기화 | 그 실행만 초기화. 버튼에 대상 날짜 표시 |

새 실행 날짜는 서울 기준으로 계산한다. UTC의 toISOString().slice(0,10)이나 호스트의 현지 날짜를 그대로 사용하지 않는다. 기존 날씨 날짜도 서울 기준을 유지한다.

시계 바늘·접근성 시각과 computeCountdown(nowDate, prepStartTime, departureTime)의 기기 시각 사용은 유지한다. 시계 시간대 변경은 이번 범위에서 제외한다. 일반 화면 비교는 브라우저 시간대를 Asia/Seoul로 맞춘다. 별도 UTC 호스트 시험에서는 실행 날짜 키가 서울 기준인지 확인한다.

### 6.3 v1 이전

1. v2 문서 존재 여부를 먼저 확인한다. 유효한 v2가 있으면 v1을 다시 읽어 덮어쓰지 않는다.
2. v1 원문, 기존 피드백 설정, 기존 축하 날짜를 일일 정규화 전에 읽는다.
3. 원문 문자열을 legacy-v1-backup에 보관한다. 상태 문서와 같은 트랜잭션에서 저장한다.
4. 기존 진행은 실제 lastStampedDate의 morning에만 넣는다. true인 항목을 기존 배열 순서로 doneOrder에 넣는다.
5. 축하 날짜는 그 날짜의 morning.finaleClaimed에 연결한다. 진행 날짜와 다르다고 오늘 날짜로 바꾸지 않는다.
6. 기존 설정·호칭·고정 그림·피드백 설정을 보존한다. 기존의 이미 문서화된 기본값 정규화 외에 추가 삭제를 하지 않는다.
7. 오늘 날짜의 after_school은 전부 pending으로 시작한다. 기존 morning 완료를 하원으로 복사하지 않는다.
8. 상태와 이전 표시를 한 번에 커밋한다. 중단 후 재실행은 커밋 유무로 판단한다.
9. v1 localStorage와 기존 미디어 DB는 자동 삭제하거나 새 진행으로 계속 덮어쓰지 않는다.

이전의 readwrite 트랜잭션 안에서 state 키를 다시 확인한다. 이미 있으면 그 문서를 사용하고 이전·백업 쓰기를 생략한다. state가 없을 때만 백업·상태·이전 표시를 생성한다. 두 탭의 동시 초기화에도 먼저 생성된 새 진행을 덮어쓰지 않는다.

v1 JSON이 손상됐거나 진행 날짜가 유효하지 않다면 원문을 보존한다. 검증 가능한 설정은 복구하되 불확실한 도장을 오늘 완료로 만들지 않는다. 복구 내역과 남은 문제를 부모 설정에 표시한다. 새 v2가 손상된 경우에는 이 초기 이관 경로로 되돌아가 덮어쓰지 않는다.

## 7. 그림·미디어 계약

### 7.1 저장 경계

| 종류 | 저장소 | 정책 |
| --- | --- | --- |
| 기존 등원 GIF/WebP 풀 | family_dashboard_media_v1 | 기존 키·레코드·Blob·삭제 동작 유지 |
| 신규 하원 GIF/WebP 풀 | family_dashboard_media_v2 | DB 버전 1, mediaPool store. 설계 당시 명칭은 family_dashboard_after_school_media_v1이었으며 실제 구현 이름은 routine_media.js의 상수를 따른다. |
| 기존 공통 마스코트·도장·등원 고정 그림 | v2 preferences.customImages | v1 값을 보존 |
| 하원 공통 고정 그림 | v2 afterSchoolImages | 기존 공통값 보존 |
| 하원 테마 고정 그림 | v2 afterSchoolImagesByTheme | 테마·행동별 최대 24개 슬롯 |

하원 미디어의 ID는 after_school:${themeId}:${stepId}:${normalizedRelPath}다. 레코드에는 id, routineId, theme, step, relPath, displayName, mimeType, size, blob, addedAt을 저장한다. 인덱스는 byRoutineThemeStep=[routineId,theme,step]다.

기존 clearMediaByTheme()는 레코드의 theme만 보고 지운다. 따라서 기존 DB 안에 routineId 필드만 추가하는 방식은 구버전과 공존할 때 안전하지 않다. 하원 DB 분리는 이 기존 동작을 바꾸지 않고 삭제 범위를 분리하기 위한 결정이다.

등원 DB의 원본을 복제하거나 새 ID로 대량 재저장하지 않는다. 새 어댑터가 morning이면 기존 모듈로 위임하고, after_school이면 신규 DB를 사용한다.

### 7.2 등록·조회·삭제

테마 키는 babyshark, pororo, tayo, numberblocks, numberblocks610, carbot이다. 여섯 테마 모두 같은 네 하원 행동 키를 사용한다. 테마 선택 후 등록·교체·해제는 보이는 테마와 행동에만 적용한다. 빈 맵·테마 키 생략·슬롯 키 생략·슬롯 null은 모두 공통 그림을 참조한다. 테마 그림을 해제한 뒤 실제 표시할 그림을 미리보기로 확인한다. 등원 마스코트·도장은 기존 경로, 하원 마스코트·도장은 afterSchoolSettings.customImages에서 읽는다.

- 아이 보드와 부모 설정은 선택한 루틴·테마의 네 행동에 해당하는 미디어만 조회한다. 등원은 기존 저장 키를 사용하고, 두 루틴 모두 같은 행동 안에서 기존 레코드 키 순서를 보존한다.
- 단일 슬롯 업로드는 열려 있는 부모 설정의 routineId·themeId·stepId를 명시적으로 캡처한다.
- 업로드 도중 모드가 바뀌어도 시작한 슬롯에 저장한다. 늦은 응답이 현재 다른 모드의 미리보기를 덮어쓰지 않도록 context 토큰을 확인한다.
- 하원 ZIP의 권장 경로는 after_school/<themeId>/<stepId>/<filename>이다. 넘버블록스 1~5(`numberblocks`)와 6~10(`numberblocks610`)은 경로의 범위 표기(`1~5`, `6~10`, `610` 등)로 구분하며 범위가 없는 넘버블록스 경로는 현재 선택한 넘버블록스 테마를 따른다. 카봇(`carbot`)은 경로에 `carbot`, `hello_carbot`, `카봇`, `헬로카봇` 표기를 포함하면 자동 분류한다.
- 옷, 가방 같은 단어만 보고 하원 파일을 등원 슬롯에 등록하지 않는다. 모호한 일괄 파일은 미분류로 남기고 슬롯 지정 등록을 안내한다.
- 기존 등원 ZIP 분류 규칙은 morning 범위에서 유지한다. ZIP 항목의 로컬 헤더와 중앙 디렉터리, 해제 크기·CRC를 대조한다. 개별 파일은 최대 50 MiB다. 한 배치의 저장 실패는 전부 취소하고 앞서 저장한 배치는 보존한다.
- poster/, posters/, 숨김 파일·메타데이터 제외는 기존 규칙을 따른다. ZIP 일괄 가져오기는 압축 해제 전에 미분류 항목을 제외하고 소규모 배치 단위로 IndexedDB에 스트리밍 저장하며 진행 상태를 표시해 대용량 단일 ZIP을 분할 없이 등록할 수 있다.
- 삭제는 현재 루틴·테마·행동 범위에 한정한다. 이름이 같은 다른 모드의 파일은 보존한다.

### 7.3 표시 우선순위와 선택 고정

하원 고정 후보는 테마·행동 그림 → 공통 행동 그림 순서다. 아기상어·뽀로로는 고정 후보 → 해당 테마·행동의 풀 → 내장 그림 순서로 표시한다. preferThemeMedia를 사용하는 타요 친구들·넘버블록스 1~5·넘버블록스 6~10·카봇은 해당 풀 → 고정 후보 → 내장 그림 순서다. 다른 테마나 등원 행동 그림으로 대체하지 않는다. 하원 기본 그림은 4개의 행동이 구별되는 정지 SVG를 제공한다. 등록된 그림이 없어도 동작해야 한다.

하원 랜덤 선택은 (dateKey,routineId,themeId)별 mediaRecordId를 저장한다. 같은 날 새로고침·모드 왕복·테마 왕복은 그 선택을 복원한다. 선택한 파일이 삭제됐거나 읽을 수 없으면 해당 슬롯만 다시 선택하고 기본 그림으로 폴백한다. 다시 뽑기를 누를 때만 현재 하원·테마의 선택을 명시적으로 바꾼다.

등원의 기존 앱 열기·테마 전환·날짜 변경에 따른 재선택 동작은 이번 변경에서 유지한다. 하원 정책 때문에 등원 선택 시점을 바꾸지 않는다.

현재 활성 카드만 애니메이션을 재생한다. 나머지와 움직임 감소 상태는 정지 프레임을 사용한다. object URL은 화면에서 참조가 끝난 뒤 해제한다. 모드 왕복 중 이전 URL을 너무 일찍 해제하거나 계속 누적하지 않는다.

### 7.4 필요한 그림

신발 벗어 정리, 겉옷 놓기, 가방 놓기, 손 씻기용 네 행동 그림을 준비한다. 기존 등원 그림을 역재생하거나 옷 입기 그림을 겉옷 정리에 재사용하지 않는다. 첫 구현은 내장 정지 그림과 업로드 연결까지 완료한다. 대량 캐릭터 GIF 제작은 별도 작업이며 기능 구현의 완료를 가로막지 않는다.

## 8. 완료 효과·소리

기존 4개 도장 완료의 움직임과 음원을 유지한다. 최초 큰 피날레의 사용 여부는 날짜·루틴별로 분리한다. 취소 후 다시 완료하면 순차 점프는 재생할 수 있지만 큰 피날레는 다시 예약하지 않는다. 단순 렌더링·새로고침·모드 왕복·다른 탭 알림은 어느 축하도 시작하지 않는다.

완료 효과의 순서는 실제 완료 순서가 아니라 화면에 놓인 done 카드의 순서다. doneOrder는 취소용이고, 축하 배열은 고정 카드 순서에서 done만 고른다.

- 순차 점프 시작: 저장 성공 후 600ms.
- 각 점프 길이: 240ms.
- 시작 간격: 265ms. done 카드에 0부터 연속 효과 인덱스를 부여한다.
- 큰 피날레: 기존 1,700ms 시점 유지.
- skipped 카드에는 도장·점프·색종이를 붙이지 않는다.
- 부모의 생략 조작만으로 종료 상태가 된 경우에는 접근성 완료 안내만 갱신한다. 축하를 시작하지 않는다.
- 무음·징글 끔·움직임 감소·문서 숨김 상태를 존중한다.
- 취소·초기화·모드 전환·숨김은 예약된 점프와 소리를 중단한다.

기존 CSS의 nth-child() 지연값은 생략 카드가 있으면 빈 박자를 만든다. 완료 효과 배열의 인덱스로 --stamp-wave-delay를 계산해 3개 도장의 점프를 연속 배치한다. 등원 4개일 때 기존 600/865/1130/1395ms가 그대로 나와야 한다.

기존 ready.wav에는 4개의 음이 들어 있으므로, 생략 상태에서 그대로 재생하면 네 번째 음이 남는다. 3개 도장용 web/audio/ready-3.wav를 추가하고 기존 4개 음원은 수정하지 않는다. 3개 음은 각 점프 정점에 맞추고 큰 피날레가 있는 경우 기존 1,700ms 시점에 화음을 둔다. 순차 점프만 재생하는 경우에는 피날레 부분 전에 종료한다. 실제 파일의 음 구간과 길이를 확인해 경계를 정하며 임의 오프셋으로 원본을 자르지 않는다. 기존 생성 원본이 있으면 재사용하고, 없다면 재현 가능한 작은 생성 스크립트와 사용 음원 출처를 남긴다.

stamp-audio.js의 제안 인터페이스는 unlock(), stamp({completionCount:0|3|4, finale:boolean}), undo(), stop()이다. unlock은 무음으로 사용자 제스처에서 호출한다. 저장 이후 지연 때문에 기존 220ms 방어 조건으로 정상 음원이 모두 누락되지 않도록 효과 기준 시각을 별도로 전달하거나 커밋 시점에서 시작한다. 실패한 저장에는 소리를 내지 않는다.

## 9. Python 상태 API와 서비스 워커

### 9.1 v1 보존

기존 GET/POST /api/state, 기존 schema, .local/dashboard_state.json, --state-file 동작은 유지한다. v2 문서나 하원 그림 키를 v1 payload에 섞지 않는다. 기존 v1 테스트를 삭제해 호환성을 숨기지 않는다.

### 9.2 v2 사본 계약

| API | 입력·출력 |
| --- | --- |
| GET /api/health | 기존 값 + stateApiVersions:[1,2] |
| GET /api/v2/state | {serverRevision:0 이상의 정수,state:StateV2 또는 null} |
| POST /api/v2/state | {expectedServerRevision:0 이상의 정수,state:StateV2} |
| 성공 | {serverRevision:이전+1,state:저장 상태} / HTTP 200 |
| revision 충돌 | HTTP 409, REVISION_CONFLICT. 서버 상태 변경 없음 |
| 형식 오류 | HTTP 400, INVALID_STATE. 상태 변경 없음 |
| 크기 초과 | HTTP 413, PAYLOAD_TOO_LARGE. 5,000,000바이트 초과 |
| 저장 실패 | HTTP 500, STATE_WRITE_FAILED. 메모리 상태도 기존 값 유지 |

새 파일은 기본 .local/dashboard_state_v2.json이며 별도 --state-v2-file로 지정한다. 기존 v1 파일을 새 형식으로 덮어쓰지 않는다. 파일에는 serverRevision과 state를 함께 기록한다. v2 파일이 없는 경우와 손상되어 읽을 수 없는 경우를 구분한다. 손상된 원본을 보존하고 복구 전까지 빈 상태나 revision 0으로 덮어쓰지 않는다. 임시 파일의 원자 교체 성공 후 메모리와 응답을 확정한다. 프로세스 재실행 뒤 serverRevision을 복원한다.

브라우저 revision과 serverRevision은 다른 카운터다. 서버는 다중 기기 병합의 권위 저장소가 아니다. 브라우저의 로컬 커밋이 성공하면 서버 실패와 관계없이 도장 진행은 유지한다.

### 9.3 초기 복원과 전송 경계

v2 오류 응답의 공통 형식은 `{"ok":false,"error":"REVISION_CONFLICT"}`이며, §9.2의 HTTP 상태별 코드를 `error`에 넣는다. GET의 빈 사본은 `{"serverRevision":0,"state":null}`이다. 기존 사본 읽기·검증 오류는 서버 오류로 처리한다. 서버는 실제 UTF-8 요청 바이트 수를 검사하고 검증·revision 비교·원자적 파일 교체를 하나의 쓰기 순서로 처리한다. 두 작성자가 같은 revision을 보내면 한 요청만 성공한다. v1 사용자·그림·원문이나 내부 파일 경로를 오류 본문에 포함하지 않는다.

서버에서 v2 사본이 비어 있고 기존 v1 저장 파일이 있으면 빈 브라우저의 최초 복원에서만 v1을 읽어 이전한다. 기존 브라우저 v1 또는 v2가 있으면 기기 자료를 우선한다. 서버 복원 중 늦은 응답과 충돌해도 로컬 입력은 보존한다. 손상된 상태·413·네트워크 실패에서 맹목적으로 같은 자료를 반복 전송하지 않는다. 사본 상태를 부모 영역에 표시한다. 재전송은 최신 유효 상태와 마지막 확인 revision을 사용한다.

기본 서버는 `127.0.0.1`에 바인딩한다. LAN 공유는 명시적인 `--host`로 선택한다. 클라이언트는 localhost·127.0.0.1·사설 IPv4 전체 주소를 판별하고, health가 v2를 광고할 때만 v2를 사용한다. 정적 Pages·인증 가족 보드의 동작에는 이 API를 요구하지 않는다.

- 이번 부팅 이전에 브라우저 v2와 v1이 모두 없었던 경우만 서버 상태의 초기 복원 후보로 삼는다.
- v2 state가 없고 v1 상태가 있으면 검증 후 v1 이전 경로를 적용할 수 있다.
- 화면 시작을 위해 기본 v2 문서를 먼저 만들 수 있다. 초기 복원은 이 부팅의 초기화에서 생성한 기본 문서이고 revision이 여전히 0일 때만 허용한다. 생성 권한을 얻지 못한 탭은 다른 탭의 기본 문서를 자기 부팅의 문서로 취급하지 않는다.
- 서버 응답 전 로컬 조작이나 다른 커밋이 발생했으면 그 응답을 폐기한다. 복원 트랜잭션 안에서 초기화 소유 토큰과 revision을 다시 검사한다. 기본 문서 생성 때 기록한 토큰은 별도 메타데이터로 보관하며 API 상태에 전송하지 않는다.
- 복원 성공 시 로컬 revision을 1 증가시킨다. 서버 payload의 revision 값을 로컬 변경 번호로 그대로 복사하지 않는다. 시작 당시 이미 v2가 있었다면 revision 0이어도 복원 대상에서 제외한다.
- 대기 요청은 하나만 유지하고 추가 변경은 최신 문서 하나로 합친다. 순서가 뒤집힌 서버 응답으로 로컬 상태를 되돌리지 않는다.
- 409이면 서버 전송을 중단하고 부모 상태 안내에 충돌을 표시한다. 자동 병합·강제 덮어쓰기·v1 우회 전송을 하지 않는다.
- 충돌 중지 상태와 마지막으로 확인한 서버 revision을 브라우저의 로컬 미러 메타데이터에 보관한다. 탭 종료·새로고침·오프라인 왕복에도 중지를 복원한다. 재실행 때 서버 revision이 달라졌거나 기준을 잃었다면 로컬 진행만 허용하고 부모 확인 전 자동 POST를 보류한다. 충돌 이후의 자동 POST는 0회여야 한다. 이 메타데이터도 API payload에서 제외한다.

충돌 재개는 로컬 서버 사용 시에만 부모 설정에서 이 기기 상태 사본 저장을 명시적으로 선택할 때 허용한다. 재조회한 serverRevision으로 현재 로컬 상태를 전송하고 재충돌하면 다시 중단한다.
- 새 v2 판독기는 afterSchoolImagesByTheme가 없는 이전 상태도 읽는다. 새 필드를 거부하는 구형 v2 사본 서버가 400을 반환하면 부모에게 표시하고 전송을 중단한다. 새 필드를 삭제해 재전송하거나 v1으로 우회하지 않는다.
- 풀의 Blob·object URL·원문 백업은 API에 보내지 않는다. 기존 고정 그림의 data URL은 설정에 포함될 수 있으며 총 크기 한도를 넘으면 사본 저장만 실패한다.
- 복원된 mediaRecordId에 해당 Blob이 현재 브라우저에 없으면 기본 그림을 사용한다. 서버 사본을 미디어 전체 백업으로 안내하지 않는다.

### 9.4 SW 묶음

새 JS 모듈과 ready-3.wav를 SHELL_ASSETS에 포함한다. 모든 import의 release 쿼리, HTML release meta, CACHE_VERSION이 같은 묶음을 가리켜야 한다. 배포의 SHA 치환 구조를 유지하고 새 파일이 치환 대상에 포함되는지 확인한다.

새 묶음의 필수 자산 하나라도 실패하면 설치를 성공 처리하지 않는다. 캐시 쓰기가 실패하면 모든 쓰기가 끝난 뒤 이번 설치가 만든 불완전한 캐시만 제거한다. 낱말 그림도 CSS와 같은 release를 사용한다. 기존 설치와 새로 설치한 프로필을 구분해 검사한다. 상태 DB·기존 GIF DB를 캐시 정리 대상으로 취급하지 않는다. scope·start_url·설치 출처를 바꾸지 않는다.

## 10. 구현 시 영향 파일

아래 추가·수정 구분은 설계 당시의 변경 유형이다. R6 구현 파일이 작업본에 있으며, 실행 확인 범위는 인계서 §13.3을 따른다. 같은 책임의 모듈을 중복 생성하지 않는다.

| 구분 | 경로 | 책임 |
| --- | --- | --- |
| 추가 | web/routines.js | 두 루틴 정의와 문구 |
| 추가 | web/routine_state.js | 순수 전이·파생 상태·서울 날짜·v1 변환 |
| 추가 | web/routine_store.js | v2 IndexedDB·CAS·초기화·탭 갱신 |
| 추가 | web/routine_media.js | 등원 기존 DB 위임·하원 전용 DB |
| 추가 | web/local_state_sync.js | 선택적 v2 사본·초기 복원 |
| 추가 | web/after_school_view.js, web/after_school.css | R6 카드 상태·중앙 패널 제거·등원 숨김 속성 복원 |
| 추가 | web/routine_settings.js, web/routine_settings.css | 독립 설정 탭·24슬롯·명시적 보드 열기 |
| 추가 | web/routine_weather.js | 서울 내일 예보·캐시·목표 날짜 경합 |
| 수정 | web/app.js | 기존 렌더러·조작부와 내일 일별/시간별 예보·캐시를 연결 |
| 수정 | web/assets.js | 하원 네 행동 기본 그림. 기존 등원 자료 보존 |
| 수정 | web/index.html | 부모 모드·테마별 그림 입력·겉옷 조작, 상단 모드 탭·카드 상태·내일 예보의 접근성 이름 |
| 수정 | web/styles.css | 생략 상태·완료 효과 인덱스. 공통 크기 유지 |
| 수정 | web/stamp-audio.js | 무음 unlock·3/4개 완료 소리 선택 |
| 추가 | web/audio/ready-3.wav | 3개 도장용 징글 |
| 수정 | web/sw.js | 새 자산 캐시·동일 묶음 버전 |
| 추가 | src/app/state_v2.py | v2 검증·원자 저장·서버 revision |
| 수정 | src/app/server.py | v1 보존, v2 경로와 capability |
| 설계 원본 대조 | contracts/api/dashboard_state_v2.schema.json | StateV2 원본 계약 |
| 설계 원본 대조 | contracts/api/dashboard_state_v2_write.schema.json | expectedServerRevision + state 요청 계약 |
| 추가 | tests/test_routine_state.py | Node 순수 상태·명령·날짜 계약을 pytest에서 실행 |
| 추가 | tests/test_routine_persistence.py | 이전·IDB 실패·충돌·늦은 응답 |
| 추가 | tests/test_after_school_browser.py | 하원 UI·같은 레이아웃·효과·제스처 |
| 추가 | tests/test_after_school_media.py | 루틴별 등록·조회·삭제·구버전 격리 |
| 추가 | tests/test_after_school_weather.py, tests/test_routine_editor.py, tests/test_routine_feedback.py | 내일 예보·독립 설정·효과와 합성 셸 검사 |
| 추가 | tests/test_after_school_offline.py | A22/A23 필수 자산 실패·재시도·영속 프로필 종료 후 두 모드 오프라인 실행 |
| 추가 | tests/test_state_v2_api.py | v2 JSON/API/재시작·실패 원자성 |
| 수정 | tests/test_fullstack.py, tests/test_browser_e2e.py, tests/test_supplies_browser.py | 구현할 v2 UI에 맞는 fixture/검증 + v1 API·이전 시험 유지 |
| 설계 원본 대조 | docs/features/FEAT-004-after-school-routine.md | 기능 계약·depends_on·checks |
| 수정 | docs/product/PRD.md, docs/system/DESIGN.md, docs/system/ARCHITECTURE.md, docs/system/QUALITY.md, docs/product/GALAXY_TAB_S7_GUIDE.md | 두 루틴·저장·사용법·검증·남은 실기기 범위 |
| 대조 | 기존 FEAT-001, FEAT-002 | 넓은 공통 소스 의존 범위의 영향 확인. FEAT-003 파일은 현재 작업본에 없으므로 등록된 기능으로 간주하지 않는다. |
| 필요 시 수정 | config/workflow.toml | 실제 새 시험의 커버리지·시간 근거가 있을 때만 체크 설정 변경 |

기존 web/media_store.js는 등원 전용 동작을 유지한다. 공개 가능한 순수 파서 재사용을 위한 최소 수정 외에는 전면 개편하지 않는다. 기존 web/supplies.js와 준비물 수집·게시 정책은 기능 확장 대상이 아니다.
