# CLEAN_ROOM_SPEC — family_dashboard

> Zero-base reimplementation specification. Every constant, schema limit, route, state invariant, and error code in `family_dashboard` is anchored here and in [contracts/domain_spec.json](../../contracts/domain_spec.json) (zero PII, synthetic dates, default child name `"친구야"`).

## 1. Single Declarative Domain Spec (`contracts/domain_spec.json`)
- **Themes (`themes`)**: `babyshark`, `pororo`, `tayo`, `numberblocks`, `numberblocks610`, `carbot`.
- **Routines (`routines`)**:
  - `morning`: `step1`, `step2`, `step3`, `step4` (`"아침 먹기"`, `"세수·양치"`, `"옷 입기"`, `"가방 챙기기"`).
  - `after_school`: `shoes_away`, `outerwear_away` (skippable), `bag_away`, `wash_hands`.
- **Fixed Location (`fixedLocation`)**: `{ id: "gangdong-sangil", name: "서울 강동구 상일동", lat: 37.5566, lon: 127.1654 }`.
- **Defaults**: `theme="babyshark"`, `childName="친구야"`, `legacyReplacedChildName="우리 딸"`, `schoolLabel="어린이집"`, `departureTime="08:50"`, `prepStartTime="07:50"`.
- **Limits**: `MAX_BODY_BYTES=5_000_000` (UTF-8), `MAX_REVISION=9_007_199_254_740_991` (`2**53 - 1`), `MAX_IMAGE_LENGTH=2_000_000`, `MAX_ZIP_ENTRY_BYTES=52_428_800` (50 MiB), `childName` 1..20 code points, `schoolLabel` 1..20, `location.id` 1..32, `location.name` 1..40.
- **Build-Time Sync (`python -m app.domain_sync --check`)**: Verifies `dashboard_state.schema.json`, `dashboard_state_v2.schema.json`, `supplies.schema.json` enums/limits, and in-place `@generated` blocks in `web/routines.js`, `web/supplies.js`, `web/routine_weather.js`, plus constants in `web/assets.js` and `web/app.js`.

## 2. Backend HTTP & Persistence Contract (`src/app/`)
- **Zero Runtime External Dependencies**: `src/app/*.py` uses Python 3.11+ standard library only (`jsonschema` is dev-only).
- **Ports (`json_store.py`)**: `StatePort` (`load`, `save`), `ClockPort` (`today_iso`), `AssetPort` (`read_asset`); concrete adapters `JsonFilePort`, `InMemoryStatePort`, `SystemClock`, `FixedClock`, `FilesystemAssetPort`, `InMemoryAssetPort`. All disk writes go through `atomic_write_json` (`NamedTemporaryFile` + `flush` + `os.fsync` + `os.replace`, `indent=2` for v1, `indent=None` for v2) and `decode_json` (rejects duplicate keys and `NaN`/`Infinity`).
- **Routes (`DashboardRouter` / `LegacyStateStore` / `StateV2Store` / `server.py`)**:
  - `GET /api/health` -> `200` JSON `{ ok: true, items, app: "family_dashboard", themes, stateApiVersions: [1, 2], legacyStateAvailable }`.
  - `GET /api/state` -> `200` v1 JSON or `500 {"ok": false, "error": "STATE_READ_FAILED"}` if startup file was corrupt.
  - `POST /api/state` -> partial/full merge, trims strings, maps `"우리 딸" -> "친구야"`, forces `FIXED_LOCATION`, expands 6-key legacy `customImages`. Returns `200` validated v1, `400 INVALID_STATE`, `413 PAYLOAD_TOO_LARGE`, `500 STATE_READ_FAILED`, or `500 "Unable to persist dashboard state"`.
  - `GET /api/v2/state` -> `200` `{"serverRevision": int, "state": StateV2 | null}` or `500 STATE_READ_FAILED`.
  - `POST /api/v2/state` -> requires `{"expectedServerRevision": int, "state": StateV2}` (no defaults/migration). Returns `200 {"serverRevision": prev+1, "state"}`, `400 INVALID_STATE`, `409 REVISION_CONFLICT` (mismatch or `MAX_REVISION`), `413 PAYLOAD_TOO_LARGE`, `500 STATE_READ_FAILED`, or `500 STATE_WRITE_FAILED`.
  - `GET /` or `GET /<rel_path>` -> static file with `Cache-Control: no-cache`, or `404`. Rejects `\x00`, `\`, `:`, control chars, `*?"<>|`, and `..` segments before `Path` resolution.
- **HTTP Request Framing**: POST requires single `Content-Type: application/json`, no `Transfer-Encoding`, single numeric `Content-Length` with `0 < length <= 5_000_000`. API responses set `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.

## 3. StateV2 & Routine State Machine (`web/routine_state.js`, `web/routine_store.js`, `web/local_state_sync.js`)
- **Commands**: `selectRoutine`, `complete`, `undo`, `setCoatSkipped` (`after_school` `outerwear_away` only), `resetRoutine`, `setMediaSelection`, `updatePreferences`.
- **Formal Invariants**:
  - `I1` (`doneOrder` bijection): `doneOrder` has no duplicates and equals `{id | steps[id] === "done"}`.
  - `I2` (`finaleClaimed` monotonicity): `finaleClaimed` never transitions `true -> false` under any command; `playFinale` fires at most once per `(dateKey, routineId)`.
  - `I3` (Cross-mode isolation): `morning` commands never mutate `after_school` progress/settings and vice versa.
  - `I4` (Skippable confinement): Only `after_school` `outerwear_away` may be `"skipped"`.
  - `I5` (CAS & bounds): `expectedRevision !== document.revision` throws `REVISION_CONFLICT`; `MAX_SAFE_INTEGER` blocks further increments.
  - `I6` (`local_state_sync`): Only activates on `localhost`, `127.0.0.1`, or RFC1918 private IPv4; writes `SYNC_IN_FLIGHT` before POST; pauses permanently on `409`/`413`/`500`/timeout/`INVALID_ENVELOPE` until explicit `syncNow()`.
  - `CE-9` (After-school non-prefix hole): `setCoatSkipped(true)` -> `complete(bag_away)` -> `setCoatSkipped(false)` leaves `outerwear_away="pending"` before `bag_away="done"`, so `validateStateV2` allows non-prefix `done` states.
- **Storage Keys**: IndexedDB `family_dashboard_state_v2` store `documents` (via `createRoutineStore`): `state`, `legacy-v1-backup`, `pre-r5-state-backup`, `bootstrap-meta`, `migration-recovery`, `mirror-meta`, `after-school-play:<YYYY-MM-DD>`. Legacy `localStorage`: `family_dashboard_state_v1`, `family_dashboard_stamp_feedback_v1`, `family_dashboard_stamp_celebration_day`.

## 4. Weather, Supplies, Media, SW & UI Contracts
- **Weather (`web/routine_weather.js`)**: `FORECAST_MAX_AGE_MS = 10_800_000` (3h), `CURRENT_MAX_MS = 3_600_000` (1h), `TOMORROW_HOURS = [9, 12, 15, 18]`, `COMMUTE_HOURS = [9, 16]`, `KST_OFFSET_MS = 32_400_000`, `tempC ∈ [-100, 100]`, `rain ∈ [0, 100]`, `pm10`/`pm25 >= 0`, `Open-Meteo` / `Asia/Seoul` / `32400`. `tomorrowDateKey` returns `null` on invalid/out-of-range inputs; `localStorage` keys `family_dashboard_weather_cache_v2` and `family_dashboard_air_forecast_v1`.
- **Supplies (`web/supplies.js`, `createSuppliesController`)**: Zero-import module. `schemaVersion=1`, `states={READY, EMPTY, NEEDS_REVIEW, AUTH_REQUIRED, PENDING}`, `deadlineStates={PENDING, ON_TIME, LATE, MISSED}`, `EVENING_PREVIEW_HOUR_KST=20`, `MAX_SUPPLIES_ITEMS=200`, `MAX_BULLETINS=20`, `MAX_PREPARATIONS=25`. `PROTECTED_TEXT` blocks URLs, emails, `0xx/+82` phones, `<>`, `\p{Cc}`, `\p{Cf}` across `items`, `bulletins`, `monthlyCalendar`, and `preparations`. `familySupplies` strips routine items (`원복`, `운동화`, `개인 물병`). `schoolWeek` rolls to next Monday at Friday `>= 20:00 KST` or weekends. Adaptive polling: `2m` (`120_000`) during update windows / non-ready states, `15m` (`900_000`) otherwise.
- **Media (`web/media_store.js`, `web/routine_media.js`, `createRoutineMedia`)**: DBs `family_dashboard_media_v1` (`mediaPool`, index `byThemeStep`) and `family_dashboard_media_v2` (`mediaPool`, index `byRoutineThemeStep`). Streaming ZIP parser (Store=0, Deflate=8, CRC-32, 50 MiB limit, 16 MiB / 4-item batches).
- **Service Worker (`web/sw.js`)**: `CACHE_VERSION = "v43"`, `SHELL_ASSETS` exact 29-item bundle, `no-store` rejected, navigation checks `family-dashboard-shell` content `2`.
- **UI & Audio (`web/app.js`, `web/stamp-audio.js`, `web/after_school_view.js`, `web/after_school_play.js`)**: Hold durations `UNDO_HOLD_MS=1500`, `PARENT_HOLD_MS=3000`, clock expand `650ms`; audio clips `stamp.wav`, `paper.wav`, `ready.wav`, `ready-3.wav`, `word-voice.wav` (`WORD_VOICE_RATE`).
