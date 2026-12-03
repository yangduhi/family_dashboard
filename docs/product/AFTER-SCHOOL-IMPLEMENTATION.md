# 하원 4단계 구현 인계서

2026-12-01 KST 설계를 기준으로 한 R6 구현 계약이다. 네 테마·카드 중심 진행·모드별 독립 설정·서울 내일 예보를 포함한다. 설계 작업 식별자는 `TASK-AFTER-SCHOOL-DESIGN`, 구현 작업 식별자는 `TASK-AFTER-SCHOOL-FOUR-STEPS`다. [FEAT-004 §2~10](../features/FEAT-004-after-school-routine.md)과 이 문서 §11~14를 함께 사용한다. 원문은 같은 날짜의 「패밀리대시보드 하원 4단계 — 상세 설계 및 Codex 구현 지시서」 R3다.

R6 UI·상태 저장·미디어·내일 예보·로컬 v2 API를 기반으로 현행 셸 계약은 `v28`이다. 하원 카드 전체의 T 전용 자료와 공통 DOM·렌더러 정책은 FEAT-004 §3.5를 따른다. 등원 화면·자료는 유지한다. [§13.3](#133-r6-구현과-재현-검증)은 재현 가능한 시험과 실행 근거 연결을 정의한다. 계약 변경만으로 구현·배포 완료를 확정하지 않는다. 최신 실행 결과·정확한 시험 수치·수락 상태는 Project Control의 특정 후보·파일 해시와 해당 CI 실행에 바인딩한 근거에서 확인한다.

## 구현 시작 기준 — 2026-12-01 설계 이력

참조 대화의 마지막 사용자 요청은 “상세 설계안을 작성 바람. 이를 codex 에게 프로젝트 컨트롤 기반 구현을 지시할 예정.”이었다. 이번 설계 후보는 그 인계 자료다. 후속 구현에 사용할 지시문은 §14에 있으며, R3 원문에서 고정한 행동 순서와 공통 배치에 R6의 독립 설정 탭·카드 진행·시계 옆 내일 날씨 요구를 합쳤다.

설계 당시 셸은 `v25`였으며 R6 구현 셸은 `v26`이다. 준비물의 금요일 20:00 KST 전환과 미확인 미래 날짜 정책을 유지한다. 설계 이력은 실제 배포 리비전이나 최신 실행 결과를 확정하지 않는다.

| 요구 | 구현 단계 | 산출물 또는 진입점 | 인수 항목 |
| --- | --- | --- | --- |
| H01 고정 행동 | T02·T05 | routines, 상태 전이, 카드 렌더러 | A02·03·05~08 |
| H02 공통 셸·4카드 | T05 | 공통 시계·날씨 영역과 네 카드의 열/폭 | A01·25·26 |
| H03 짧은 제목과 안내 | T05 | 카드·접근성 안내·시계 tick | A02·24 |
| H04 겉옷 생략·복구 | T02·T05 | 부모 설정, 단계 전이 | A05~08·14 |
| H05 진행·취소·초기화 분리 | T02·T03·T05 | reducer, IDB 커밋, 부모 버튼 | A03·04·07~13·16 |
| H06 기존 설정과 자료 보존 | T03·T04 | v1 이전, 미디어 등록·삭제 | A17~19·22·23 |
| H07 도장·소리·움직임 | T05 | 홀드·효과 취소, 3/4음 재생 | A09·10·13·14 |
| H08 부모 모드 선택·복원 | T03·T05 | bootstrap, 모드 선택 | A04·12·13·15 |
| H09 날짜 경계 | T02·T03 | KST 키, 열린 실행 context | A15~17 |
| H10 오프라인·갱신 | T07 | 기존 SW 설치에서 새 셸로 전환 | A22·23·26 |
| H11 상태 API 호환 | T06 | v1 부분 POST, v2 스키마·서버·미러 | A20·21 |
| H12 검증·검토 연결 | T01·T07 | FEAT, 최신 후보 검토, 이력 생성 | A01~31 결과표와 §11.4 |
| H13 4테마×4행동 그림 입력 | T03·T04·T06 | 부모 그림 설정과 v2 선택 맵 | A27 |
| H14 목적지 없는 진행 표시 | T02·T05 | 네 행동 상태와 실제 완료·생략 수 | A28 |
| H15 하원 전체 값은 서울 T=내일 | T05·T07 | 대표 기온·상태·미세먼지 T 동일 정각, 시간별 T09/12/15/18, 체감·강수 T09/16, 우측 일별도 T. 독립 TTL·조회 실패·목표일 검증 | A29 |
| H16 가운데 패널 폐기 | T05 | 등원 공통 헤더 배치의 내일 날씨, 네 행동 카드의 실제 상태 | A30 |
| H17 등원·하원 독립 설정 | T03·T04·T05·T06 | 상단 모드 탭, 모드별 저장, 명시적 보드 열기 | A31 |

### 설계 단계 증거 — 2026-12-01 당시 결과

v2 계약은 프로젝트 루트에서 `.venv/Scripts/python.exe -m pytest tests/test_after_school_design_contract.py -q -p no:cacheprovider`로 재검사한다. 계약 시험은 로컬 스키마만 사용한다. 실제 서버·브라우저의 v2 동작은 T03·T05·T06에서 검증한다.

2026-12-01 KST 설계 조사에서는 기존 v1 API를 확인했고 v2는 스키마 설계 단계였다. 현재 R6의 v2 동작은 §13.3의 API 시험으로 재현한다. 설계 당시 조사 결과를 현재 후보의 실행 근거로 재사용하지 않는다.

- **현재 제품** — 격리 후보의 기존 pytest 결과와 브라우저·로컬 v1 결과를 확인한다. 준비물의 금요일 19:59:59/20:00 KST 경계는 `node --test tests/test_supplies.mjs`로 재현한다.
- **v2 계약** — 프로젝트 Python의 Draft 2020-12 검증기와 날짜 format checker로 로컬 스키마 참조를 해석한다. 네 단계 초기 상태, 겉옷 생략, 겉옷을 마지막에 완료한 예는 허용한다. 불가능한 날짜·다른 단계 생략·중복 또는 누락된 doneOrder·공개할 수 없는 추가 필드·잘못된 revision은 거부한다. HTTP 본문 크기, 동시 커밋, 쓰기 실패의 원자성은 구현 후 검사한다.
- **화면 시안** — 합성 상태에서 1280×800과 800×1280 CSS px를 비교한다. 현재 카드, 생략 카드와 실제 도장 수, 내일 날씨, 부모 설정 제어가 식별되는지 본다. 2026-12-01 PNG와 측정표는 과거 설계 이력으로 보존한다. 2026-12-02의 등원 공통 날씨 배치는 원본 시안을 재생성하지 않고 별도 제품 실행 근거로 확인한다. §13의 터치와 업데이트 기준은 작동하는 제품에서 다시 검사한다.
- **설계 인계** — 설계 후보의 현재 본문과 스키마를 읽고 해시를 확인한다. 설계 후보의 통과는 이 문서에 예정된 A01~A31의 실행 결과에서 제외한다.

## 11. Project Control 실행 계약

### 11.1 런타임과 초기 진입

아래 PowerShell은 관제 실행 권한이 있는 작업에서 사용할 예시다. 검증 대상 체크아웃의 루트에서 절대 경로를 구한다. 런타임·검증 인터프리터는 해당 환경과 config/workflow.toml에서 확인한다.

```
$familyProject = (Resolve-Path -LiteralPath '.').Path
$familyPcPython = Join-Path $env:LOCALAPPDATA 'ProjectControl\runtimes\0.1.2\Scripts\python.exe'
$familyPython = Join-Path $familyProject '.venv\Scripts\python.exe'
$familyTaskId = 'TASK-AFTER-SCHOOL-FOUR-STEPS'
Set-Location -LiteralPath $familyProject

& $familyPcPython -m project_control doctor --project $familyProject
& $familyPcPython -m project_control status --project $familyProject
```

각 명령의 종료 코드를 확인한 뒤 다음 단계로 간다. 오류가 났는데 뒤 명령이 성공했다는 이유로 전체를 통과 처리하지 않는다.

작업 시작 시 AGENTS와 변경할 디렉터리의 추가 규칙, config, 현재 TASK/DASHBOARD, 기준 문서, git diff를 읽는다. 현재 미커밋 변경의 소유 범위를 기록한다. 강제 reset·clean·덮어쓰기로 깨끗한 상태를 만들지 않는다. 최신 기반 조정이 필요하면 기존 변경을 보존한 상태에서 차이를 검토한다.

begin 전에 같은 작업 ID의 존재·요청·현재 상태를 확인한다. 동일 작업이면 지원되는 이어가기 절차를 사용한다. 다른 작업이면 충돌하지 않는 새 ID를 정한 뒤 begin한다. 기존 키즈노트 대기 작업을 이 요구로 덮어쓰거나 기존 후보를 자동 수락·반려·종결하지 않는다.

```
& $familyPcPython -m project_control begin --project $familyProject `
  --task-id $familyTaskId `
  --title '하원 4단계 보드 구현' `
  --request '등원과 같은 4카드 셸의 신발·겉옷·가방·손 씻기 하원 루틴을 R6 상세 설계에 따라 구현하고 상태 분리·기존 자료 이전·회귀 검증을 완료한다.'
```

위 begin 예시는 해당 ID가 새 작업인 경우에 사용한다.

### 11.2 기준 문서 연결

FEAT-004는 이미 등록된 설계 원본이다. 구현 때 `depends_on`과 `checks`를 대조하고 실제 API와 실행 영수증을 함께 연결한다.

기존 FEAT-001도 넓은 공통 소스 의존 범위를 가지므로 새 FEAT만 추가하고 끝내지 않는다. 최신 verify가 영향 문서로 분류한 모든 원본을 대조한다.

### 11.3 검증·검토·갱신

```
& $familyPython -m pytest tests -q -p no:cacheprovider
& $familyPcPython -m project_control verify --project $familyProject --task-id $familyTaskId
& $familyPcPython -m project_control record-review --help
```

설치된 0.1.2 명령 형식은 `record-review --project <절대경로> --input <검토 입력 JSON>`이다. 실행 환경이 바뀌면 도움말을 다시 확인한다. 최신 verify가 만든 CAND, RUN, 요청 개정, 검토 대상 파일 해시와 문서 doc_sha256을 연결한다. 이 설계서의 조사 해시를 구현 후보 해시로 재사용하지 않는다.

독립 검토자는 후보 코드·계약·변경 문서를 실제로 읽고 판정한다. 검토한 파일·범위·발견 사항·남은 미확인을 기록한다. 같은 에이전트의 자체 점검을 독립 검토라고 표기하지 않는다. 수정이 생기면 새 verify와 새 후보 검토를 수행한다.

```
& $familyPcPython -m project_control refresh --project $familyProject
& $familyPython -X utf8 "$familyProject\scripts\task_history.py"
& $familyPython -X utf8 "$familyProject\scripts\task_history.py" --check
& $familyPcPython -m project_control status --project $familyProject
```

VS Code의 Refresh Views는 refresh와 이력 생성을 포함하지만 --check는 별도다. Verify 작업의 기본 UI 명령은 task-id를 생략하므로 이번 구현에서는 위처럼 새 작업 ID를 명시한다.

`fullstack_smoke`의 실행 명령·의존 범위·제한 시간은 `config/workflow.toml`을 따른다. 시간이 초과하면 느린 원인을 확인하고 필요한 설정 변경의 권한과 근거를 기록한다. 시험을 빼거나 무조건 PASS로 바꾸어 한도를 맞추지 않는다.

### 11.4 인계 종료 상태

```
execution_status = PASS
input_integrity = CONFIRMED
applicability = CURRENT
unclassified_files = []
can_accept = true
status = WAITING_APPROVAL
```

이는 모든 필수 구현 게이트를 충족했을 때의 목표다. 미실행 필수 항목이 있으면 사실대로 남긴다. 실제 도구가 산출하지 않은 값을 손으로 맞추지 않는다. accept는 현재 프로젝트 규칙에 따라 사용자에게 남긴다. 배포·push·기존 후보 수락에는 해당 범위의 별도 승인이 필요하다.

## 12. 단계별 구현 계획

각 Task는 검증 가능한 산출물 단위다. UI 문구만 바꾸는 임시 완료를 만들지 않는다. T01→T02→T03을 먼저 수행한다. 이후 T04와 T06은 파일 소유 범위를 나누면 병렬 작업이 가능하다. T05에서 통합하고 T07에서 후보 전체를 검증한다.

### T01. 작업 기반과 문서 계약

Files: AGENTS·config·기존 FEAT·PRD·git diff 읽기, 기존 FEAT-004와 이 인계서, 영향 문서 수정.

Consumes: 사용자 4단계 요구, R6 설계, 현재 작업 상태. Produces: 새 task ID, 변경 기반 목록, H01~H17가 연결된 기능 원본.

- 현재 관제·git·추가 규칙을 확인한다.
- 기존 변경을 보존한 작업 범위와 기준 파일 해시를 기록한다.
- 별도 구현 작업을 begin으로 등록한다.
- 등록된 FEAT-004와 영향 문서를 구현 후보에 연결한다.
- 본문 §2~10과 FEAT의 모드·행동 키·예외 규칙이 같은지 대조한다.

통과: 기존 후보·원장을 임의 변경하지 않았고, 구현 대상과 제외 범위가 기능 원본에서 명확하다.

### T02. 순수 루틴 상태와 날짜

Files: 추가 web/routines.js, web/routine_state.js, tests/test_routine_state.py.

Consumes: §4·5의 Command/RunContext. Produces: getRoutine, seoulDateKey, getRunView, reduceRoutineCommand, migrateLegacyV1.

- 고정 순서, 겉옷 생략, 복구 후 실제 마지막 완료 취소를 검사하는 실패 시험을 작성한다.
- 잠긴 단계 complete와 다른 행동 skipped가 거절되는지 시험한다.
- 날짜 경계·doneOrder 집합 불일치·서로 다른 루틴 분리의 실패 시험을 확인한다.
- 정해진 순수 함수와 validator를 구현한다.
- 위 시험을 실행해 통과를 확인한다.

```
& $familyPython -m pytest tests/test_routine_state.py -q -p no:cacheprovider
```

필수 단언: 복구한 겉옷을 마지막 완료하면 undo는 outerwear_away를 취소한다. 손 씻기를 취소해도 더 앞선 pending 겉옷이 active다. 현재 날짜와 관계없이 다른 날짜·모드는 변하지 않는다.

### T03. 영속 저장·이전·탭 충돌

Files: 추가 web/routine_store.js, tests/test_routine_persistence.py. 테스트에 필요한 최소 fixture는 공통화한다.

Consumes: T02의 순수 reducer. Produces: bootstrapDashboard, commitCommand, subscribeToState, StateV2 영속 계약.

- v1 이전 전후의 호칭·테마·고정 그림·완료 상태·축하 날짜 보존 시험을 작성한다.
- 선택 맵 afterSchoolImagesByTheme가 없는 기존 v2를 그대로 읽는다. updatePreferences의 afterSchoolThemeImagePatch 한 건은 현재 revision에서 해당 슬롯만 수정하고, 공통값과 다른 슬롯을 보존한다. 이전 상태에서 첫 모드 설정 쓰기 전 afterSchoolSettings를 같은 커밋에서 독립 초기화한다. 등원의 변경 뒤에 이전값을 복사하지 않는다.
- 이전 트랜잭션 중단 후 재실행 시험을 확인한다.
- 저장 실패와 두 탭의 같은 revision 충돌 시험을 작성한다.
- 상태와 백업을 같은 트랜잭션에 저장하는 모듈을 구현한다.
- 날짜별 복원과 열린 context 유지, 변경 알림 수신의 무효 입력 처리를 구현한다.
- 실패 시 성공 효과 0회, 충돌 명령 재적용 0회, 원본 삭제 0건을 확인한다.

```
& $familyPython -m pytest tests/test_routine_persistence.py -q -p no:cacheprovider
```

통과: 새로고침·오프라인·이전 중단·다중 탭에서도 어느 모드의 저장 상태도 다른 모드에 덮이지 않는다.

### T04. 하원 그림과 미디어 범위

Files: 추가 web/routine_media.js, tests/test_after_school_media.py; 수정 web/assets.js. 설계 당시 테스트 제안명은 test_routine_media.py였으며 실제 파일은 test_after_school_media.py다.

Consumes: 고정 routine/step 키, 기존 media_store의 등원 API. Produces: 루틴 범위를 받는 load/put/clear 및 하원 내장 그림.

- 같은 theme·같은 filename의 등원/하원 파일 충돌 시험을 작성한다.
- 구버전 등원 테마 전체삭제 후 하원 Blob이 남는지 시험한다.
- 기존 등원 자료를 복제하지 않는 어댑터와 하원 DB를 구현한다.
- 하원 내장 행동 그림 네 개를 추가한다. 부모가 각 테마의 네 슬롯에 고정 그림을 등록·교체·해제하고, 실제 적용된 고정·공통·모음·기본 출처를 미리 볼 수 있게 한다. 타요·넘버블록스의 모음 우선 순서를 유지한다.
- 명시 슬롯·ZIP 분류·늦은 업로드 응답·삭제된 선택의 폴백을 확인한다.

```
& $familyPython -m pytest tests/test_after_school_media.py -q -p no:cacheprovider
```

통과: 하원 등록·삭제·다시 뽑기로 등원 파일 또는 선택을 변경하지 않는다. 미등록 상태의 네 행동도 알아볼 수 있다.

### T05. 기존 화면 통합과 피드백

Files: web/app.js, web/index.html, web/styles.css, web/stamp-audio.js, 추가 web/audio/ready-3.wav, tests/test_after_school_browser.py; 기존 브라우저 fixture 조정.

Consumes: T02 상태 view, T03 커밋 결과, T04 미디어 API. Produces: 공유 셸·독립 카드 배치의 두 모드와 부모 모드·생략·초기화 조작.

- 같은 상태·날씨 fixture·테마로 등원/하원의 주요 경계가 일치하는 시험을 작성한다.
- [시안 측정표](after-school-layout.md)와 A01·A25·A30을 대조한다. 하원의 중앙 패널을 통째로 제거하고 헤더와 카드 사이에 빈 공간이 남지 않게 배치한다.
- 부모 모달 맨 위 등원·하원 탭 중 선택한 모드의 폼만 표시한다. 편집 탭과 아이 보드 모드를 분리하고 ‘이 모드 열기’를 연결한다. 하원 탭은 테마·행동 그림과 겉옷 조작을 제공한다.
- 하원 진행은 네 행동 카드에 표시한다. 헤더에서는 시계 옆의 행동 문장과 개수를 제거한다. 내일 날씨는 등원 기본 배치의 최대 630 CSS px·오른쪽 정렬을 공유하며 화면 폭 840 CSS px 이하에서는 시계 아래 행에 둔다. 실제 수는 접근성 상태에 남긴다. 별도 상태 줄이나 목적지를 추가하지 않는다.
- 하나의 `.weather-zone` DOM·공통 렌더러에서 등원은 기존 화면·자료를 유지하고 하원은 서울 D=오늘, T=내일의 자료만 선택한다. 대표 기온·상태와 미세먼지는 현재 서울 시각과 같은 T 정각(D19:30이면 T19:00), 시간별 기온은 T09/12/15/18시, 하단 등원·하원 체감온도·강수확률은 T09/16시, 기존 우측 `내일` 일별 아이콘·최저·최고도 실제 T다. 오늘·모레·다른 정각으로 대체하지 않는다.
- 날짜·정각·출처·기상/대기질 각각의 조회 시각(KST)과 `저장된 예보`는 공통 카드 `aria-description`·`title`의 보조 설명으로 제공한다. 별도 하원 DOM·렌더러·하단 출처 줄을 만들지 않는다. 독립 TTL 3시간·각 조회 실패·부분 누락·유효한 0·목표일·위치·정각·자정 응답 처리는 FEAT-004 §3.5로 검증한다. 화면 폭 570 CSS px 이하에서는 등원처럼 시간별 기온을 다음 행에 둔다. 2026-12-01 시안의 가로폭 확장·세로 시계 옆 배치와 수치는 과거 이력으로 보존하며 현재 배치 기준으로 사용하지 않는다.
- renderProgress/renderCards/renderClockAndCountdown를 상태 읽기 중심으로 연결한다.
- 완료·취소 핸들러를 커밋 결과에 연결하고 기존 홀드·포인터 방어를 유지한다.
- 3개 도장용 음원을 만들고 3/4개 효과 선택을 구현한다.
- 생략·복구·정상 짧은 탭·긴 홀드·빠른 탭·홀드 해제 후 재도장 방지·키보드 활성화·모드 전환·실패 표시 시험을 실행한다.
- 기존 시계·날씨·준비물·테마·음원 회귀를 실행한다.

```
& $familyPython -m pytest tests/test_after_school_browser.py tests/test_browser_e2e.py tests/test_supplies_browser.py -q -p no:cacheprovider
```

통과: 하원 문구가 시계 tick 뒤에도 유지된다. 3개 완료에는 3개 도장과 3개 순차 음만 나온다. 재렌더로 축하가 시작되지 않는다.

### T06. v2 API와 선택적 로컬 사본

Files: 추가 src/app/state_v2.py, 설계된 v2 schema 2개 대조, web/local_state_sync.js, tests/test_state_v2_api.py; 수정 src/app/server.py, 관련 fullstack 테스트.

Consumes: StateV2 계약. Produces: §9의 v1/v2 공존과 serverRevision 사본 계약.

- v1 정상 요청이 계속 통과하고 v2 필드는 v1에서 거절되는 시험을 유지한다.
- v2 정상 저장·재시작·400·409·413·쓰기 실패 시험을 작성한다.
- 이전 v2 공통 그림 사본과 16개 테마별 슬롯의 GET/POST 왕복을 검사한다. 새 필드에 400을 반환하는 구형 서버에는 필드 제거·v1 우회·자동 재전송 없이 사본 오류를 알린다. afterSchoolSettings가 없는 구형 상태와 독립 설정이 있는 새 사본의 왕복을 확인한다.
- Python 검증과 원자 저장, health capability를 구현한다.
- 빈 브라우저 초기 복원과 느린 서버 응답 폐기를 구현한다.
- 서버 장애·409가 로컬 도장 성공을 되돌리지 않는지 확인한다.

```
& $familyPython -m pytest tests/test_state_v2_api.py tests/test_fullstack.py -q -p no:cacheprovider
```

통과: 브라우저와 Python validator가 같은 상태를 허용·거절한다. 원자 파일 저장 실패 후 서버 GET은 이전 상태를 반환한다.

### T07. 설치 갱신·회귀·관제 인계

공개 Pages는 검증한 커밋의 `web/`을 사용한다. 가족 셸을 준비할 때는 `node scripts/prepare-shell.mjs <검증한 web 디렉터리의 절대 경로>`를 사용한다. 배포 전에 서비스 워커의 필수 자산과 중첩 모듈·음원까지 같은 release로 포함되는지 검사한다. 가족 운영 버전의 코드와 바인딩을 식별하고, 셸 교체 전후의 배포 버전과 되돌릴 버전을 기록한다.

Files: web/sw.js, tests/test_after_school_offline.py, 기존 배포·SW 테스트, 영향 문서. 새 실행 근거는 프로젝트의 evidence 규칙을 따른다. 이미 디스크에 있는 A28 숨김 속성 복원과 T07 자산·업데이트 수정을 보존한다.

Consumes: 통합 코드와 최신 문서. Produces: 최신 후보의 실제 검증·검토 영수증, 자동 보기, 남은 실기기 항목.

- 새 모듈과 음원을 같은 SW 묶음에 넣는다.
- 기존 SW가 제어하는 같은 프로필·출처에서 업데이트와 자산 일부 실패를 시험한다.
- 전체 pytest와 A27~A31를 실행한다. 모드 복귀, 오프라인·캐시 만료 및 재설치 후의 범위를 기록한다.
- 최신 verify 후보를 만들고 영향 문서 전체를 대조한다.
- 독립 검토의 지적을 수정한 뒤 영향 범위 자체 시험을 수행한다. 관리 대상 코드·문서·설정이 바뀌면 새 verify로 후보를 만들고 새 후보를 검토한다.
- 최신 후보·문서 해시에 record-review를 연결한다.
- refresh, task_history 생성, --check를 실행한다.
- §13의 실제 실행 결과와 NOT_RUN을 구분해 인계한다.

통과: 필수 구현 검증이 통과하고 최신 후보가 현재 파일과 일치한다. S7 실기기가 미확인이라면 이를 따로 명시하며 출시 완료로 보고하지 않는다.

## 13. 인수 기준과 증거

아래 표는 R6 인수 계약이다. 설계 당시에는 예정 시험이었으며, 재현 시험과 실행 근거 연결은 §13.3을 따른다. 시험 파일 존재·시안 검증·부분 실행을 A01~A31 전체 PASS로 바꾸지 않는다.

A01~A25와 A27~A31는 구현 인계 검증이고, A26은 출시 전 실기기 검증이다. 현재 프로젝트가 실기기를 해당 후보의 필수 게이트로 요구한다면 그 규칙을 따른다. 설계 문구만으로 관제의 미충족 필수 조건을 면제하지 않는다.

| ID | 상황 | 통과 조건 | 소유 Task |
| --- | --- | --- | --- |
| A01 | 4개 테마·같은 단계 상태의 모드 비교 | 공유 좌우 여백·카드 폭 차이 1 CSS px 이내, 동일 열 수·터치 크기 기준. 하원 카드 시작 Y·높이·헤더 내용은 A28~A30 적용 | T05 |
| A02 | 네 행동과 접근성 안내 | 순서·제목·안내 문구가 §3과 일치 | T05 |
| A03 | 잠긴 단계·중복 완료 | 현재 pending만 완료, 잘못된 명령은 쓰기 없음 | T02 |
| A04 | 등원 2개 완료 후 하원·왕복 | 두 진행 및 각 모드 설정 보존 | T03·T05 |
| A05 | 신발 전 겉옷 생략 | 신발 active 유지, 겉옷 skipped만 반영 | T02 |
| A06 | 겉옷 생략 후 나머지 완료 | 처리 4/4, 도장 3, 생략 카드 도장 없음 | T05 |
| A07 | 생략 복구→겉옷 완료→취소 | 겉옷만 취소, 실제 doneOrder 일치 | T02·T05 |
| A08 | 생략 복구→직전 손 도장 취소 | 겉옷·손 pending, 겉옷 active | T02 |
| A09 | 완료 10초 뒤 직전 도장 홀드 | 여전히 취소 가능. 제어 시간에서 1499ms 미실행/1500ms 실행 | T05 |
| A10 | 정상 탭·키보드·빠른 탭·다른 포인터·홀드 이탈 | 정상 완료 유지, 중복 완료·다음 카드 전파·홀드 해제 후 재도장 없음 | T05 |
| A11 | 저장 실패·트랜잭션 abort | 완료/효과 확정 없음, 이전 문서 보존, 다시 입력 가능 | T03 |
| A12 | 같은 revision의 두 탭 명령 | 한 번만 커밋, stale 명령 자동 재적용 없음 | T03 |
| A13 | 전체 완료·재완료·새로고침 | 재완료 순차 점프, 큰 피날레 최대1회, 복원 효과0회 | T05 |
| A14 | 3/4개 완료 음·무음·움직임 감소 | done 개수와 효과 일치, 생략 음 없음, 설정 준수 | T05 |
| A15 | 자정·다른 기기 시간대 | KST 키 일치, 열린 실행 보존, 새 시작은 오늘 morning | T02·T03 |
| A16 | 하원만 초기화 | 등원·그림·설정·당일 피날레 사용 표시 보존 | T03 |
| A17 | v1 이전 중 종료·중복 실행 | 원문·설정 보존, 이중 이전 없음, 지난 진행 날짜 보존 | T03 |
| A18 | 모드별 같은 이름 그림·구버전 삭제 | 다른 모드 자료 삭제0건, Blob 복제0건 | T04 |
| A19 | 선택 그림 삭제·늦은 업로드 응답 | 해당 슬롯만 폴백, 다른 화면 그림 오염 없음 | T04 |
| A20 | v1/v2 API·서버 재시작 | 호환 유지, schema 정합, 사본 revision 보존 | T06 |
| A21 | 느린 초기 복원·409 후 탭 종료/재실행·파일 쓰기 실패 | 로컬 새 도장 저장, 부모 재개 전 자동 POST 0회, 쓰기 실패 후 서버 상태 보존 | T06 |
| A22 | 이전 SW→새 SW·필수 자산 실패 | 일관된 묶음, 설정·기존 GIF·새 진행 보존 | T07 |
| A23 | 오프라인 새 문서 실행 | 두 루틴·설정·등록 그림·기본 조작 동작 | T07 |
| A24 | 반복 모드 전환·기존 기능 | 시계·날씨·키즈노트 유지, 금요일 19:59:59/20:00 KST 전환과 미래 미확인 표시 유지, 조회·리스너 중복 없음 | T05 |
| A25 | 브라우저 세로 800×1280 | 주요 조작부 겹침·잘림 없음, 기존 반응형 동작 유지 | T05 |
| A26 | 실제 S7 기존 설치 | 홈 실행·실제 터치·업데이트·오프라인·재실행 확인 | T07/기기 검증 |
| A27 | 테마별 하원 그림의 입력·해제·사본 복원 | 16슬롯 구분, 나머지 슬롯·등원·공통값 보존과 미리보기 일치 | T03·T04·T06 |
| A28 | 목적지 없는 진행·완료·생략·복구 | 네 행동 카드의 상태·접근성·완료 수 일치, 숨긴 트랙이 등원에서 복원 | T02·T05 |
| A29 | 하원 전체 T 예보와 독립 실패·자정 처리 | 대표 T 동일 정각·T09/12/15/18·체감/강수 T09/16·우측 T 일별, 부분·0·독립 TTL·위치·날짜·정각·보조 설명 검증 | T05·T07 |
| A30 | 하원 중앙 패널 제거와 공간 재배치 | 헤더 바로 아래 카드, 중복 상태 목록·고정 슬로건·빈 행 0개, 가로·세로 읽기와 터치 가능 | T05 |
| A31 | 부모 상단 탭, 설정 분리·이관·저장 복구 | 한 번에 한 패널, 상대 모드 값 보존, 탐색만으로 아이 모드 전환 0회 | T03·T04·T05·T06 |

**A27 실행.** Playwright·IndexedDB·로컬 v2 API fixture에 구형 공통 그림과 서로 식별되는 테스트 파일 16개를 준비한다. 부모 설정에서 네 테마를 왕복하고 각 행동에 고정 그림과 모음을 등록한다. 교체·삭제·새로고침·사본 왕복 뒤 선택한 한 칸과 다른 15칸의 값을 비교한다. 고정 후보는 테마값 다음 공통값이다. 타요·넘버블록스는 풀 우선, 나머지는 고정 우선이다. 테마를 바꾼 뒤 도착한 업로드는 처음 슬롯에 저장하고 현재 미리보기를 바꾸지 않아야 한다. ZIP의 모호한 항목은 미분류, 알 수 없는 키는 400, 저장 충돌 때 기존 값과 다른 탭 선택을 보존한다.

**A28 실행.** Playwright에서 네 테마 각각 1280×800·800×1280으로 시작한다. 신발 완료 → 겉옷 생략 → 가방·손 완료 직후에는 도장 3개, 생략 1개, 현재 단계 0개다. 겉옷을 복구하면 가방과 손의 도장이 유지되고 겉옷이 현재 단계가 된다. 겉옷 완료 후 그 도장을 취소하면 도장 3개, 생략 0개, 현재 단계는 겉옷이다. 각 시점에서 카드의 상태·표시 순서와 접근성 안내를 대조한다. 하원의 트랙·이동 마스코트·목적지·출발 배지는 화면과 접근성 트리에서 빠지고, 등원으로 돌아가면 복원된다. 저장 실패 fixture에서는 직전 카드 상태와 개수가 유지된다.

**A29 실행.** Playwright 가상 시각과 D/T/모레의 기온·상태·대기질·체감·강수·일별 값이 서로 다른 응답을 사용한다. D19:30에서 대표 기온·상태와 PM10·PM2.5가 T19:00인지 확인한다. 정각 변경 뒤에는 새 T 정각을 선택한다. 시간별 T09/12/15/18시, 등원·하원 체감·강수 T09/16시, 우측 `내일`의 실제 T 일별 아이콘·최저·최고를 각각 대조한다. 오늘·모레·인접 정각 대체를 거절한다. 서울 금→토, 12월 31일→1월 1일, 자정을 통과한 열린 하원 실행에서도 같은 규칙을 확인한다. 기상 성공/대기질 실패와 반대 조합, 각 API의 503·오프라인을 재현한다. 각각의 조회 시각과 TTL 3시간 경계·초과·미래 조회 시각을 검증하며 한쪽 성공이 다른 쪽의 시효를 연장하지 않아야 한다. 날짜·위치·정각 불일치, 누락 정각·부분 자료·구 캐시·0°C·강수 0%·대기질 0·뒤집힌 최저/최고·미지원 코드를 각각 주입한다. 유효한 저장 예보만 해당 출처에 사용하고 나머지 확인한 값은 보존한다. 공통 카드 `aria-description`·`title`에서 적용일·대표 정각·출처별 조회 시각(KST)과 `저장된 예보`를 확인한다. 자정·위치 변경 이전에 시작한 늦은 응답은 폐기하고 새 목표를 한 번 조회한다. 모드 왕복 때 DOM·렌더러·요청이 중복되지 않고 등원 화면·자료가 기존과 같아야 한다. 재현 진입점은 [브라우저 시험 파일](../../tests/test_after_school_browser.py)과 [날씨 단위 시험](../../tests/test_after_school_weather.py)이다.

**A30 실행.** v29부터 헤더와 행동 카드 사이의 숫자·낱말 한 줄을 추가로 확인한다. 하원 용어를 표시하는 기존 접근성 이름을 확인한다. 네 테마·두 방향에서 초기, 겉옷 생략, 전체 완료, 겉옷 복구 상태를 캡처한다. 기존 등원 진행 패널의 레이아웃 상자가 없고 새 가운데 줄과 카드 그리드가 차례로 배치되는지 확인한다. 모드 왕복 후에도 `.weather-zone` DOM이 한 개이며 공통 렌더러가 같은 대표 기온·상태·미세먼지, 시간별 네 칸, 우측 일별, 하단 등원·하원 슬롯을 사용해야 한다. 같은 화면 폭의 등원과 날씨 폭·오른쪽 정렬·행 배치를 비교한다. 최대 폭 630 CSS px와 화면 폭 840 CSS px 이하의 시계 아래 행을 확인한다. 날짜·시각·출처·저장 예보는 공통 카드 `aria-description`·`title`에서 읽고 별도 하원 하단 출처 줄이 없는지 확인한다. 840/841 및 570/571 CSS px 경계에서 행 전환과 좁은 화면의 시간별 기온 다음 행 배치를 확인한다. 과거 시안의 날씨 좌표·폭·카드 Y/높이를 현재 기대값으로 사용하지 않는다. 헤더 및 다른 위치에 고정 행동 문구·개수 배지가 없는지 확인하고, 각 카드의 조작부·날씨·설정 버튼이 잘리지 않는지 검사한다. 등원으로 돌아가 기존 화면·자료·트랙·카운트다운을 비교한다.

**A31 실행.** 테마·소리·그림이 있는 기존 v2에서 시작해 첫 변경을 등원에서 하는 경우와 하원에서 하는 경우를 각각 검사한다. 상단 탭을 키보드와 터치로 왕복하고 한 패널만 화면·접근성 트리·탭 순서에 있는지 확인한다. 등원은 타요·소리 켬, 하원은 뽀로로·소리 끔으로 저장한 뒤 재실행·사본 왕복 후 두 조합을 대조한다. 한 모드 마스코트 삭제, 늦은 업로드, 두 탭 같은 revision 충돌, 저장 실패에도 상대 모드 값과 진행을 보존한다. 설정 탭 탐색·닫기는 아이 보드를 유지하고 ‘이 모드 열기’ 성공 때만 그 모드가 열린다. 첫 분리 커밋을 중단한 뒤 재시도해 스냅샷·하원 설정이 1회만 생기는지 확인한다. ‘이 모드 열기’ 저장 실패 시 아이 보드와 이전 선택을 유지해야 한다. 등원의 출발 시간과 하원의 겉옷 생략은 해당 탭에만 있다.

레이아웃 비교는 같은 뷰포트·테마·글꼴 로딩·날씨 fixture·카드 상태로 수행한다. 활성/완료/대기 카드의 기존 transform 차이를 레이아웃 변경으로 잘못 비교하지 않는다. 자동 검사와 함께 초기·생략·완료 화면을 시각적으로 확인한다. ADS 게이트가 현재 NOT_APPLICABLE이어도 공유 영역과 하원 전용 배치 검증은 생략하지 않는다.

### 13.1 결과 기록 필드

후보·실행·요구 개정, 파일/문서 해시, 명령·종료 코드·실행 시간, 브라우저/기기/OS, CSS 뷰포트, 설치 출처·이전/새 버전, 케이스별 PASS/FAIL/NOT_RUN과 미확인 이유를 기록한다. 공개 문서에는 실제 가족 식별정보·인증값·키즈노트 원문·상세 비공개 영수증을 넣지 않는다.

### 13.2 구현 완료와 출시 완료

| 단계 | 보고할 수 있는 결과 |
| --- | --- |
| 자동 테스트·브라우저 시험 통과 | 해당 후보의 구현 및 확인한 브라우저 동작 완료 |
| 1280×800 에뮬레이션 통과 | 해당 CSS 크기의 레이아웃 확인 |
| S7 시험 미실행 | S7 실기기: NOT_RUN |
| 기존 설치·실제 터치·오프라인 통과 | 확인한 출처와 버전의 실기기 결과 |

S7를 사용할 수 없어도 코드·문서·자동 검증·검토까지 진행한다. 남은 기기 검증을 별도 작업으로 연결할 때는 작업 ID와 범위를 남긴다. 필수 출시 조건을 미실행 상태로 숨겨 수락 가능 표시를 만들지 않는다. 최종 사용자 수락은 프로젝트 규칙을 따른다.

### 13.3 R6 구현과 재현 검증

R6 구현은 아래 모듈과 시험에 연결한다. 명령은 검증 대상 체크아웃 루트에서 프로젝트 검증 인터프리터로 실행한다. 최신 결과와 정확한 시험 수치는 Project Control의 특정 CAND/RUN·소스 리비전·파일 해시·doc_sha256 및 해당 CI 실행에 바인딩한 실행 근거를 따른다. 로컬 릴리스 보고와 원장에 결과를 남기며, 결과 수치를 반영하기 위해 검증 뒤 제품 명세를 다시 편집하지 않는다.

| 대상 | 재현 진입점 | 검증 계약 |
| --- | --- | --- |
| T02 상태·날짜 | [test_routine_state.py](../../tests/test_routine_state.py) | 고정 순서·실제 마지막 완료·KST 키·루틴 격리 |
| T03 저장 | [test_routine_persistence.py](../../tests/test_routine_persistence.py) | 원문 보존·원자 커밋·CAS·설정 분리·초기 복원 소유권 |
| T04 미디어·설정 | [test_after_school_media.py](../../tests/test_after_school_media.py), [test_routine_editor.py](../../tests/test_routine_editor.py) | 별도 DB·16슬롯·늦은 입력·모드 격리·명시적 모드 열기 |
| T05 제품 UI | [test_after_school_browser.py](../../tests/test_after_school_browser.py) | 4테마·가로/세로·카드·완료·생략·복구·취소·등원 복귀·공통 날씨 DOM |
| A28·A30·피드백 | [test_after_school_browser.py](../../tests/test_after_school_browser.py), [test_routine_feedback.py](../../tests/test_routine_feedback.py) | hidden·inert·aria-hidden 복원·카드 중심 진행·공통 날씨 DOM·3/4개 음원·커밋 뒤 효과 |
| A29 내일 날씨 | [test_after_school_weather.py](../../tests/test_after_school_weather.py), [test_after_school_browser.py](../../tests/test_after_school_browser.py) | 모든 값 T·대표 동일 정각·독립 TTL/실패·부분 누락·0·3시간 경계·목표일/위치/정각·자정 경합·aria-description/title·저장된 예보 |
| T06 API | [test_state_v2_api.py](../../tests/test_state_v2_api.py), [test_after_school_design_contract.py](../../tests/test_after_school_design_contract.py), [test_fullstack.py](../../tests/test_fullstack.py) | v1/v2·스키마·revision·409 중지·복원·재시작·쓰기 실패 |
| T07 / A22·A23 | `test_required_new_asset_retry_and_both_modes_after_browser_restart` in [test_after_school_offline.py](../../tests/test_after_school_offline.py), cases `new-module`·`three-stamp-audio` | 필수 자산 실패·재시도·v1 보존·v2 이전·영속 프로필 종료 후 두 모드·설정·그림·오프라인 조작 |
| release 회귀 | `test_installed_family_profile_updates_without_mixing_shell_files` in [test_supplies_browser.py](../../tests/test_supplies_browser.py), `test_integrated_release_graph_and_pages_bundle_stamping_are_consistent` in [test_source_integration.py](../../tests/test_source_integration.py) | 기존 셸 갱신·release 그래프·자산 해시·API 비캐시 |
| A26 실기기 | [S7 별도 기기 확인 기록](GALAXY_TAB_S7_GUIDE.md#6-실제-s7-확인-기록) | 이전 상태는 NOT_RUN. 홈 실행·실제 터치·설치 갱신·오프라인·재부팅을 대상 버전과 기록 |

```powershell
# 검증 대상 체크아웃 루트에서 실행
$familyPython = Join-Path (Resolve-Path -LiteralPath '.').Path '.venv\Scripts\python.exe'
& $familyPython -m pytest tests/test_after_school_browser.py -q -p no:cacheprovider
& $familyPython -m pytest tests/test_after_school_offline.py -q -p no:cacheprovider
& $familyPython -m pytest tests -q -p no:cacheprovider
```

제품 UI 시험은 합성 날씨를 사용하고 서비스 워커를 차단하므로 실시간 기상·오프라인 검증과 구분한다. 오프라인 시험은 `FAMILY_DASHBOARD_OLD_WEB`가 없으면 `fresh-install-ci` 경로다. 실제 과거 셸 갱신은 변경하지 않은 이전 release의 web 입력을 이 변수로 지정한다. `FAMILY_DASHBOARD_NEW_WEB`로 새 후보 입력을 고정하고 `FAMILY_DASHBOARD_UPGRADE_DIR`로 결과 위치를 지정할 수 있다. 결과의 `prestate`, `old_release`, `new_release`, `checks`, `status`, 자산 해시를 해당 후보·CI 실행과 대조한다. 입력·출력 경로는 실행 환경에서 정하며 공개 명세에 개인 경로나 비공개 캐시 이름을 넣지 않는다.

원본 R6 시안은 [측정표](after-school-layout.md)의 검증된 합성·더미 참조 이미지다. PNG·과거 입력 해시·시안 측정은 설계 이력으로 보존한다. 실제 제품 캡처는 각 후보의 실행 산출물이며 원본 PNG를 대체하지 않는다.

FEAT-004는 `web/**`, `src/app/**`, `tests/**`, `contracts/api/dashboard_state*.json`과 관련 제품·시스템 문서를 연결한다. 등록 체크는 `fullstack_smoke`, v2 경로는 기능 front matter의 `api_endpoints`를 따른다. 기존 v1은 FEAT-001, 준비물 스키마는 FEAT-002의 계약이다. 공통 소스 변경은 이 기능들의 적용성을 함께 대조한다. 관제의 실제 등록 파일·영향 문서·최신성·수락 가능 상태는 해당 후보의 검증·검토 근거로 판정한다.

## 14. Codex 전달 지시문

아래 지시와 이 문서를 함께 전달한다.

```
D:\vscode\family_dashboard에서 FEAT-004와 이 인계서에 따라 하원 4단계를 구현하십시오.
프로젝트의 Project Control을 사용하고 Windows native 환경을 유지하십시오.

1. AGENTS.md, 변경 디렉터리의 추가 규칙, config/workflow.toml, 현재 TASK.md,
   DASHBOARD.md, PRD와 관련 FEAT를 읽으십시오. 기존 미커밋 변경과 대기 작업을
   보존하십시오. TASK-AFTER-SCHOOL-FOUR-STEPS를 조회해 같은 요청이면 이어가고 새 ID이면 begin하십시오.
2. 사용자 고정 요구는 신발 정리→겉옷 정리→가방 정리→손 씻기의 4단계와
   공통 시계·네 카드입니다. 설정 맨 위 등원·하원 탭을 분리하고 한 번에 한 모드의 설정만 보여 주십시오. 네 테마와 네 행동 그림, 소리·호칭·마스코트·도장을 모드별로 저장하십시오.
   가운데 패널을 폐기하십시오. 내일 날씨는 등원과 같은 기본 헤더 배치로 최대 630 CSS px·오른쪽 정렬을 사용하고 화면 폭 840 CSS px 이하에서는 시계 아래 행에 두십시오. 행동 문장과 완료·생략 수는 적지 마십시오. 네 카드에서만 현재·대기·완료·생략을 확인할 수 있게 하십시오. 하원에 별도의 진행 줄을 만들지 마십시오.
   v28 날씨는 하나의 .weather-zone DOM과 공통 렌더러를 사용하십시오. 등원 화면·자료는 그대로 유지하십시오. 서울 기준 D=오늘, T=내일이며 하원 전체 값은 T만 쓰십시오. 대표 기온·상태와 미세먼지는 현재 서울 시각과 같은 T 정각(D19:30이면 T19:00), 시간별 기온은 T09/12/15/18시, 하단 등원·하원 체감온도·강수확률은 T09/16시를 선택하십시오. 기존 우측 내일 일별 아이콘·최저·최고도 실제 T를 사용하고 오늘·모레·다른 정각으로 대체하지 마십시오. 날짜·적용 정각·출처·각 조회 시각(KST)과 저장된 예보는 공통 카드 aria-description/title의 보조 설명으로 밝히고 별도 하원 하단 출처 줄을 만들지 마십시오. 기상·대기질의 독립 TTL 3시간·각 조회 실패·날짜·위치·정각·부분 누락·유효한 0·자정 경합을 FEAT-004 §3.5대로 지키십시오. 등원과 같은 반응형 배치로 화면 폭 570 CSS px 이하에서는 시간별 기온을 다음 행에 두십시오. 과거 시안 원문·PNG·측정 수치는 보존하고 충돌하는 날씨 배치를 현재 기준으로 사용하지 마십시오. 자동 모드 전환은 추가하지 마십시오.
3. FEAT-004 §2~10을 기능 계약, 이 인계서 §11을 관제 절차, §12를 구현 순서, §13을 검증 기준으로 사용하십시오.
   등록된 기능 명세와 영향 문서를 코드·상태 schema와 함께 맞추십시오.
4. 활성 단계는 first pending, 취소 대상은 doneOrder의 마지막입니다.
   취소는 1,500ms 길게 누르기이며 완료 후 제한 시간이 아닙니다.
5. 등원/하원 진행, 날짜, 생략, 미디어, 최초 피날레를 분리하고 v1 원본을
   보존하십시오. 저장 실패 또는 revision 충돌을 완료로 처리하지 마십시오.
6. 기존 v1 API와 등원 미디어 DB는 유지하십시오. 하원 전용 미디어 DB와
   v2 상태 계약은 이 문서의 경계를 따르십시오. 키즈노트 수집 정책은 확장하지 마십시오.
7. 의미 있는 단위·저장·브라우저·API·SW 회귀를 실행하고 실제 결과를 기록하십시오.
   A21의 재시작 후 409 중지와 A24의 금요일 경계를 확인하십시오. A27~A31의 입력·경계·실패 절차를 실행하십시오. A06·A07·A20~22·A27~31의 실행 증거를 FEAT-004와 후보에 연결하십시오.
   기존 테스트를 삭제하거나 NOT_RUN을 PASS로 바꾸어 통과시키지 마십시오.
8. 최신 verify 후보를 실제로 독립 검토하고 후보 파일 해시와 doc_sha256에
   record-review를 연결하십시오. 상세 CLI 옵션은 현재 --help로 확인하십시오.
9. refresh, scripts/task_history.py, scripts/task_history.py --check까지 수행하십시오.
   TASK.md/DASHBOARD.md/docs/INDEX.md와 원장·영수증 JSON을 직접 편집하지 마십시오.
10. 필수 구현 검증을 마치고 관제가 실제로 can_accept=true를 산출한 경우
    WAITING_APPROVAL로 인계하십시오. accept는 대신 실행하지 마십시오.
    필수 검증이 미완료이면 실제 상태와 사유를 남기십시오. 실기기가 없으면 가능한
    구현·검증을 모두 끝내고 S7를 NOT_RUN으로 기록하며 출시 완료를 선언하지 마십시오.
    다른 미실행 항목이 있다면 함께 표시하십시오.

통상적인 구현 선택은 설계와 현재 코드에 맞춰 진행하십시오. 요구와 프로젝트 규칙에
실제 충돌이 있을 때만 충돌 내용과 필요한 결정을 구체적으로 보고하십시오.
마지막 보고는 변경 파일, 구현 동작, 실제 실행한 검증, 후보/실행/검토 연결,
남은 실기기 항목, 사용자 결정 사항을 구분하십시오. 별도 지시 없이 push·배포·accept를
실행하지 마십시오.
```

검증 결과를 정리하면서 관리 대상 원본 문서를 다시 수정한 경우에도 새 verify·후보 검토·record-review가 필요하다. 파생 보기만 다시 생성하는 행위와 기준 원본 수정은 구분한다.

### 되돌림 원칙

기존 v1 저장 키·미디어·상태 파일을 삭제하지 않는다. 새 상태 DB를 지워 문제를 해결하지 않는다. 코드 수정이 필요하면 v2를 읽는 수정 버전을 우선한다. 구버전 코드로 되돌리면 구버전은 v2 진행을 읽지 못하므로, 되돌림이 최신 진행 복원까지 보장한다고 보고하지 않는다. 필요 시 승인된 복구 절차로 명시적으로 변환하며 자동 양방향 덮어쓰기는 하지 않는다.
