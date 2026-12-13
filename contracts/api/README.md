# API Contracts

이 폴더에 상태와 응답 JSON Schema의 기준 원본을 보관합니다.

- [dashboard_state.schema.json](dashboard_state.schema.json)은 로컬 상태 API와 보드 설정·진행 계약입니다. 공개 기본 호칭은 `친구야`이며 저장된 사용자 호칭을 유지합니다. 로컬 API와 정적 PWA의 브라우저 저장을 구분합니다.
- [dashboard_state_v2.schema.json](dashboard_state_v2.schema.json)은 등원·하원 전체 상태이고, [dashboard_state_v2_write.schema.json](dashboard_state_v2_write.schema.json)은 선택적 로컬 사본 POST 계약입니다. v1 경로·파일은 유지합니다.
- [supplies.schema.json](supplies.schema.json)은 인증된 가족 보드의 당일 준비물 응답 계약입니다. 공개 기본 보드는 준비물 API를 호출하지 않습니다. 가족 응답은 화면 메모리에만 두고 브라우저 영속 저장소·서비스 워커 캐시에서 제외합니다.

준비물 0건, 자료 부족, 인증 필요와 검증된 `EMPTY`를 구분합니다. 키즈노트 아이콘은 0건이어도 상세 상태를 열 수 있습니다. 적용일·출처·확인 근거는 [FEAT-002](../../docs/features/FEAT-002-kidsnote-supplies.md), 최신 운영 상태와 남은 검증은 [운영 종합](../../docs/system/kidsnote-supplies-activation.md)을 따릅니다. 공개 문서의 예시에 실제 아동·가족·호스트·실행 식별자나 비공개 응답 원문을 넣지 않습니다.

로컬 v2 사본은 [FEAT-004 §9](../../docs/features/FEAT-004-after-school-routine.md)를 따릅니다. health의 `stateApiVersions:[1,2]`가 지원을 표시합니다. `legacyStateAvailable`은 실제 v1 저장 파일에서 읽었거나 그 파일로 저장한 사본이 있을 때만 true입니다. 기본 생성값은 v1 복원 원본으로 광고하지 않습니다. v2 기본 파일은 `.local/dashboard_state_v2.json`이며 `--state-v2-file`로 지정합니다. 손상된 기존 파일은 500 `STATE_READ_FAILED`를 반환하고 복구 전까지 쓰기를 막습니다.

`local_state_sync.js`의 `createLocalStateSync({storage,validateDocument,migrateLegacyState,fetchImpl,location,onStatus,requestTimeoutMs})`는 `bootstrapLocalMirror({eligibleForRestore,initializationToken})`, `mirrorLatest(document)`, `syncNow()`, `getStatus()`를 제공합니다. 상태 반환은 `{available,paused,serverRevision,error}`입니다. bootstrap만 `{restored,document}`를 추가하며 복원하지 않았다면 document는 null입니다. `onStatus`에는 상태 안내만 전달합니다.

요청 제한 시간은 JSON 해석까지 기본 10초입니다. 로컬 사본 연결은 HTTP(S)의 localhost, 127.0.0.1 및 사설 IPv4 주소에서만 시작합니다.

storage에는 `readDocument`, `readMirrorMetadata`, `writeMirrorMetadata`, `restoreInitial`을 주입합니다. 기존 저장소의 `readState`, `readMirrorMeta`, `writeMirrorMeta`, `restoreInitialState(token,state)`에 연결합니다. `writeMirrorMetadata`는 객체 또는 이전 값을 받는 동기 갱신 함수를 같은 트랜잭션에서 적용합니다. `restoreInitial({state,initializationToken,expectedRevision:0})`은 저장소 트랜잭션에서 토큰·revision을 재확인하고 `{restored,document}`를 반환해야 합니다. `validateDocument`에는 `validateStateV2`를 주입합니다. 선택적인 `migrateLegacyState(raw)`는 검증된 v1 사본을 기존 이전 함수로 변환합니다.

미러 메타데이터 `{paused,serverRevision,reason,operationId?}`와 초기화 토큰은 API에 보내지 않습니다. 전송 중에만 operationId를 넣어 완료 시점에 선점한 작업과 대조합니다. 409·쓰기 실패·전송 결과 불명 뒤에는 중지를 영속 보관합니다. 부모의 명시적 `syncNow()`만 서버 번호를 재조회해 현재 로컬 문서를 전송합니다. 초기화 기능은 로컬 커밋 후 `mirrorLatest(document)`로 연결합니다. 서버 응답은 기존 로컬 문서를 덮어쓰지 않으며 Blob·원문 백업도 전송하지 않습니다.

- GET /는 정적 셸을 반환한다. 로컬 API 응답은 JSON과 `Cache-Control: no-store`를 사용한다. v1 부분 저장은 기존 값을 유지하며 그림도 슬롯별로 병합한다. 기존 v1·v2 파일 읽기 실패 시 500 `STATE_READ_FAILED`로 쓰기를 막는다. v1·v2 POST는 단일 `Content-Type: application/json`을 요구한다. 중복 키·비유한 수와 모호한 본문 길이를 거절한다. 최대 크기는 UTF-8 본문 5,000,000바이트다. 잘못된 요청은 400, 크기 초과는 413, revision 충돌은 409다.
- 별도 가족 서비스의 GET /api/supplies/today는 JSON을 반환한다. 인증 만료는 401·403 또는 로그인 경유로 처리한다. GET /api/supplies/login은 인증을 거쳐 303과 `Location: /`로 복귀한다. 두 응답 모두 `no-store`이며 공개 보드는 두 경로를 사용하지 않는다.
