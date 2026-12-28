# QUALITY — family_dashboard

실행 결과·입력 무결성·현재 적용성 기준을 정의합니다. 체크 선언은 [config/workflow.toml](../../config/workflow.toml)을 따릅니다.

## 1. 런타임 역할
- 관제 CLI는 설정된 `project-control` 런타임을 사용하며 모든 명령에 `--project <절대경로>`를 명시합니다.
- 프로젝트 검증과 로컬 서버는 `.venv/Scripts/python.exe`를 사용합니다. 개발 의존성은 `pyproject.toml`을 따릅니다.

## 2. 코드와 브라우저 검증
- 단일 도메인 스키마 동기화는 `python -m app.domain_sync --check`, 무네트워크·무디스크·고정 시계 핵심 스위트는 `tests/test_fast_core.py` 및 `tests/test_core_deterministic.mjs`로 확인합니다. 재구현 기준 명세는 [CLEAN_ROOM_SPEC](CLEAN_ROOM_SPEC.md)입니다.
- 프로젝트 루트에서 `python -m pytest tests -q -p no:cacheprovider`를 실행합니다. 필수 체크는 `fullstack_smoke`입니다.
- `tests/test_fullstack.py`는 상태·JSON Schema·Node 소비 계약·루프백 HTTP/API·배포 워크플로와 서비스 워커 계약을 확인합니다.
- `tests/test_browser_e2e.py`는 Playwright Chromium에서 차일드 락·터치 해제·테마 영속성·효과음과 움직임 감소를 확인합니다. 모킹한 날씨 결과를 실제 기상 API 검증으로 확대하지 않습니다.
- `tests/test_supplies_contract.py`, `tests/test_supplies_browser.py`는 준비물 계약과 SW 활성 브라우저의 아이콘 배치·강조·0건 상태 조회·상세 창·포커스 복귀·인증 실패·날짜 전환·오프라인을 확인합니다.
- 동일 프로필·출처에서 이전 서비스 워커로 실행한 뒤 새 버전을 적용합니다. 자산 일부 실패 시 기존 묶음의 일관성, 복구 후 업데이트, 사용자 호칭·설정·GIF 보존을 확인합니다. 새 프로필 성공만으로 기존 설치의 갱신을 확정하지 않습니다.
- 비공개 백엔드 테스트는 해당 저장소에서 별도로 수행합니다. 공개 UI 체크와 백엔드·D1·수집·게시 체크의 결과를 혼합하지 않습니다. 원격 CI의 `verify`가 실패하면 `deploy`를 실행하지 않습니다.

## 3. 운영 통과 기준과 남은 검증
- 코드 테스트 통과는 원문 의미 분석·운영 게시·S7 실기기 성공을 대신하지 않습니다. 최신 결과와 미확인은 [운영 종합](kidsnote-supplies-activation.md)에 기록하며 과거 커밋의 테스트 수를 최신 통과 수로 재사용하지 않습니다.
- 자료 충분성은 승인된 문서의 본문 전체와 공식 원본 모든 프레임, 날짜·대상·반복·조건·정정·취소의 연결로 검증합니다. 목록 종료·OCR 성공·후보 0건만으로 `EMPTY`를 확정하지 않습니다. 보호자 확인은 별도 근거로 표시합니다.
- 06:00 KST 마감은 자연 예약에서 서버에 처음 게시된 유효한 당일 결과로 검증합니다. 수동 실행이나 예약 등록 성공으로 대체하지 않습니다. 최초 게시 후 변경·누락 보완도 확인합니다.
- 인증된 기존 출처의 업데이트·오프라인·인증 만료와 S7 홈 화면 실행·실제 터치는 별도 통과 기준입니다. 자료 충분성, 자연 예약 마감, 기존 설치 적용과 실기기 확인의 미완료 항목을 운영 문서에서 계속 추적합니다.
- 실계정 검수는 원문을 승인된 환경의 메모리에서 처리하고 허용된 결과만 출력합니다. 전체 DOM·원본 이미지·미검증 이미지 영역·개인정보는 도구 출력이나 공개 영수증에 넣지 않습니다.

## 4. R6 체크와 실행 근거

R6도 등록된 `fullstack_smoke`에 포함합니다. FEAT-004는 `tests/**`와 상태 API 스키마를 연결하며 별도 미등록 체크 이름을 만들지 않습니다. 다음은 실제 시험 파일과 인수 범위입니다. 파일 존재는 실행 통과가 아닙니다.

| 시험 파일 | 확인할 계약 |
| --- | --- |
| [test_routine_state.py](../../tests/test_routine_state.py) | 순수 상태·KST 키·완료 순서·스키마 정합 |
| [test_routine_persistence.py](../../tests/test_routine_persistence.py) | v1 원본 보존·이전 중단·CAS·첫 설정 분리·초기 복원 소유권 |
| [test_after_school_media.py](../../tests/test_after_school_media.py), [test_routine_editor.py](../../tests/test_routine_editor.py) | DB·삭제 격리·24슬롯·늦은 입력·단일 탭 패널·명시적 모드 열기 |
| [test_routine_feedback.py](../../tests/test_routine_feedback.py) | 3/4개 음원·커밋 뒤 효과·합성 셸 geometry·A28 숨김 속성 복원 |
| [test_after_school_weather.py](../../tests/test_after_school_weather.py) | 내일 날짜·누락·0°C·3시간 캐시·서울 자정 경합 |
| [test_after_school_design_contract.py](../../tests/test_after_school_design_contract.py), [test_state_v2_api.py](../../tests/test_state_v2_api.py) | v2 스키마·v1 공존·사본 revision·재시작·409 중지·쓰기 실패 |
| [test_after_school_browser.py](../../tests/test_after_school_browser.py) | 실제 제품 셸의 6테마×2방향, 완료·생략·복구·홀드 취소·새로고침·등원 복귀 |
| [test_after_school_offline.py](../../tests/test_after_school_offline.py) | T07/A22·A23의 새 모듈·음원 실패 및 재시도·프로세스 종료 후 같은 프로필의 두 모드 오프라인 실행 |
| [test_source_integration.py](../../tests/test_source_integration.py), [test_supplies_browser.py](../../tests/test_supplies_browser.py) | release import 그래프·Pages 묶음 치환·기존 셸 갱신·API 비캐시 회귀 |

제품 브라우저 시험 `test_child_parent_design_and_restored_order`는 합성 날씨를 사용하고 서비스 워커를 차단합니다. 원본 시안의 fixture 렌더·실시간 기상·오프라인 갱신 결과와 구분합니다.

T07 시험은 기본 `fresh-install-ci`와 실제 이전 셸 갱신을 구분합니다. 결과의 상태·전체 체크·release·자산 해시를 특정 후보·CI 실행에 연결합니다. S7의 이전 실기기 상태는 `NOT_RUN`이며 [별도 기기 확인 기록](../product/GALAXY_TAB_S7_GUIDE.md#6-실제-s7-확인-기록)으로 갱신합니다.

재현 명령은 [인계서 §13.3](../product/AFTER-SCHOOL-IMPLEMENTATION.md#133-r6-구현과-재현-검증)에 있습니다. `fullstack_smoke`의 실행 명령·의존 범위·제한 시간은 `config/workflow.toml`을 따릅니다. 최신 실행 결과와 정확한 시험 수치는 Project Control의 특정 후보·파일 해시 및 해당 CI 실행에 바인딩한 로컬 릴리스 보고·원장 근거에서 확인합니다. 제품 명세는 시험 범위와 재현 진입점을 유지합니다.


## 5. 로컬 검증과 운영 증거

- `test_fullstack_loopback_http_and_ui`는 FEAT-001 요청과 별도로 실제 브라우저의 FEAT-004 health·v2 요청을 확인한다. v1 복원 후 도장을 눌러 v2 응답, 디스크 사본, 다시 읽은 상태와 UI가 일치해야 한다. FEAT-002의 합성 만료·로그인·복구도 확인한 뒤 영수증을 생성한다. 실계정 연결을 하지 않은 가족 API 두 건은 사유와 함께 `NOT_RUN`으로 남긴다.
- `test_supplies_stabilization.py`는 준비물 본문 지연, 정정과 취소, 재인증, 영속 저장 제외를 검사한다. 경계 폭에서의 두 모드와 부모 설정은 `test_viewport_boundaries.py`로 검사한다.
- `test_after_school_offline.py`는 모듈과 음원 다운로드 오류 및 캐시 쓰기 거절을 재현한다. 이전 설치 시험은 수정 전 Git 원본의 web 디렉터리를 `FAMILY_DASHBOARD_OLD_WEB`에 지정한다. 신규 시험에서는 이 변수를 설정하지 않는다.
