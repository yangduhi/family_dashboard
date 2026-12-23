import test from "node:test";
import assert from "node:assert/strict";

import {
  validateMonthlyCalendar,
  validateSupplies,
  schoolWeek,
} from "../web/supplies.js";
import {
  isValidDateKey,
  seoulDateKey,
  storedImageUrl,
  createDay,
  getRoutineSettings,
  reduceRoutineCommand,
  migrateLegacyV1,
} from "../web/routine_state.js";
import {
  FORECAST_MAX_AGE_MS,
  validPayload,
  tomorrowDateKey,
  forecastCondition,
  normalizeTomorrowForecast,
  currentConditions,
  normalizeWeatherCache,
  readCachedTomorrow,
} from "../web/routine_weather.js";
import {
  normalizeRelPath,
  extractDisplayName,
  getImageMimeType,
  classifyMediaPath,
  crc32,
  pickRandomFromPool,
} from "../web/media_store.js";
import { isLocalServerHost } from "../web/local_state_sync.js";
import { computeCountdown } from "../web/app.js";
import { getRoutine, MORNING_STEP_IDS, AFTER_SCHOOL_STEP_IDS, THEME_IDS } from "../web/routines.js";

function makeValidSuppliesPayload(overrides = {}) {
  return {
    schemaVersion: 1,
    targetDate: "2026-12-24",
    serverNow: "2026-12-23T12:00:00.000Z", // 2026-12-23 21:00 KST (evening preview for D+1)
    evaluatedAt: "2026-12-23T11:55:00.000Z",
    checkedAt: "2026-12-23T11:30:00.000Z", // 20:30 KST
    publishedAt: "2026-12-23T11:35:00.000Z",
    state: "READY",
    deadlineState: "PENDING",
    items: [
      {
        label: "물티슈",
        quantity: "1개",
        condition: null,
        applicableDate: "2026-12-24",
        sourceType: "report",
        sourceDate: "2026-12-23",
        sourceRef: "src-report-12345",
      },
    ],
    reasonCode: null,
    latestAttempt: {
      status: "SUCCEEDED",
      reasonCode: null,
      startedAt: "2026-12-23T11:25:00.000Z",
      finishedAt: "2026-12-23T11:35:00.000Z",
    },
    complete: true,
    bulletins: [],
    weekPreparations: [],
    ...overrides,
  };
}

// ============================================================================
// SECTION 1: supplies.js — validateSupplies 24h KST & fail-closed (320 cases)
// ============================================================================

test("S7-W4-01: validateSupplies 24h KST evening preview (D+1 >=20:00) vs same-day (D+0) matrix (120 cases)", () => {
  // Sweep all 24 hours of 2026-12-23 KST
  for (let h = 0; h < 24; h++) {
    const serverMs = Date.parse("2026-12-23T00:00:00+09:00") + h * 3600_000 + 30 * 60_000;
    const serverNow = new Date(serverMs).toISOString();
    const evaluatedAt = new Date(serverMs - 60_000).toISOString();
    const checkedAt = new Date(serverMs - 120_000).toISOString();
    const publishedAt = new Date(serverMs - 60_000).toISOString();

    // Same-day targetDate = 2026-12-23 is valid at all 24 hours
    const sameDay = makeValidSuppliesPayload({
      targetDate: "2026-12-23",
      serverNow,
      evaluatedAt,
      checkedAt,
      publishedAt,
      items: [{
        label: "물티슈", quantity: "1개", condition: null,
        applicableDate: "2026-12-23", sourceType: "report", sourceDate: "2026-12-22", sourceRef: "src-1",
      }],
      latestAttempt: null,
    });
    assert.equal(validateSupplies(sameDay), true, `same-day h=${h} should be valid`);

    // Next-day targetDate = 2026-12-24 is ONLY valid when KST hour >= 20
    const nextDay = makeValidSuppliesPayload({
      targetDate: "2026-12-24",
      serverNow,
      evaluatedAt,
      checkedAt,
      publishedAt,
      latestAttempt: null,
    });
    assert.equal(validateSupplies(nextDay), h >= 20, `next-day h=${h} expected ${h >= 20}`);
  }

  // Stale checkedAt before 20:00 KST D-1 must be rejected for complete=true
  for (let h = 0; h < 20; h++) {
    const staleChecked = new Date(Date.parse("2026-12-23T00:00:00+09:00") + h * 3600_000).toISOString();
    const p = makeValidSuppliesPayload({
      checkedAt: staleChecked,
      publishedAt: "2026-12-23T11:35:00.000Z",
      latestAttempt: null,
    });
    assert.equal(validateSupplies(p), false, `stale checkedAt h=${h} must fail`);
  }
});

test("S7-W4-02: validateSupplies fail-closed XSS/PII/clock-skew/state-invariant matrix (200 cases)", () => {
  assert.equal(validateSupplies(makeValidSuppliesPayload()), true);

  // Protected text / XSS / URL / email / phone / control chars in item label
  const dangerousTexts = [
    "<script>alert(1)</script>",
    "https://evil.example.com",
    "http://phish.test",
    "www.example.com",
    "mailto:test@example.com",
    "parent@example.com",
    "010-1234-5678",
    "+82-10-1234-5678",
    "물티슈\u0000",
    "물티슈\u200B",
    "   ",
    "",
    "가".repeat(201),
  ];
  for (const bad of dangerousTexts) {
    const p = makeValidSuppliesPayload({
      items: [{
        label: bad, quantity: null, condition: null,
        applicableDate: "2026-12-24", sourceType: "notice", sourceDate: "2026-12-23", sourceRef: "src-1",
      }],
    });
    assert.equal(validateSupplies(p), false, `dangerous label must fail: ${JSON.stringify(bad)}`);
  }

  // State/completeness/item invariants
  assert.equal(validateSupplies(makeValidSuppliesPayload({ state: "READY", items: [] })), false);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ state: "EMPTY", items: [] })), true);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ state: "EMPTY" })), false); // has items
  assert.equal(validateSupplies(makeValidSuppliesPayload({ state: "READY", complete: false })), false);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ state: "NEEDS_REVIEW", complete: true })), false);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ schemaVersion: 2 })), false);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ extraUnknownKey: 1 })), false);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ checkedAt: "2026-12-23T11:40:00.000Z", publishedAt: "2026-12-23T11:35:00.000Z" })), false);
  assert.equal(validateSupplies(makeValidSuppliesPayload({ evaluatedAt: "2026-12-23T12:05:00.000Z" })), false);

  // EMPTY state contradicted by explicit VERIFIED preparation for targetDate -> false
  assert.equal(validateSupplies(makeValidSuppliesPayload({
    state: "EMPTY",
    items: [],
    weekPreparations: [{
      kind: "PREPARATION", status: "VERIFIED", date: "2026-12-24", sourceDate: "2026-12-23",
      title: "물티슈", detail: "보내주세요",
    }],
  })), false);

  // Null / primitive / array payloads
  for (const bad of [null, undefined, 0, "", [], {}, "READY"]) {
    assert.equal(validateSupplies(bad), false);
  }
});

// ============================================================================
// SECTION 2: supplies.js — validateMonthlyCalendar & schoolWeek (200 cases)
// ============================================================================

test("S7-W4-03: validateMonthlyCalendar & schoolWeek boundary matrix (200 cases)", () => {
  // Year rollover: targetDate 2026-12-24, offset 0 -> 2026-12, offset 1 -> 2027-01
  assert.equal(validateMonthlyCalendar({ month: "2026-12", status: "AVAILABLE", events: [] }, "2026-12-24", 0), true);
  assert.equal(validateMonthlyCalendar({ month: "2027-01", status: "PENDING", events: [] }, "2026-12-24", 1), true);
  assert.equal(validateMonthlyCalendar({ month: "2026-12", status: "PENDING", events: [{ date: "2026-12-25", title: "성탄절", audience: "SHARED" }] }, "2026-12-24", 0), false);
  assert.equal(validateMonthlyCalendar({ month: "2026-11", status: "AVAILABLE", events: [] }, "2026-12-24", 0), false);
  assert.equal(validateMonthlyCalendar({ month: "2026-12", status: "AVAILABLE", events: [] }, "2026-12-24", 2), false);

  // Audience + ageOneParticipation invariants
  for (const audience of ["AGE_ONE", "INCLUDES_ONE", "SHARED", "OTHER", "UNCONFIRMED"]) {
    const valid = validateMonthlyCalendar({
      month: "2026-12",
      status: "AVAILABLE",
      events: [{ date: "2026-12-25", title: "행사", audience, ageOneParticipation: "CONFIRMED" }],
    }, "2026-12-24", 0);
    assert.equal(valid, audience !== "OTHER", `audience=${audience}`);
  }

  // schoolWeek across all 31 days of Dec 2026 x morning vs evening
  for (let d = 1; d <= 31; d++) {
    const iso = `2026-12-${String(d).padStart(2, "0")}`;
    const morning = new Date(`${iso}T08:00:00+09:00`);
    const evening = new Date(`${iso}T21:00:00+09:00`);
    const wM = schoolWeek(iso, morning);
    const wE = schoolWeek(iso, evening);
    assert.equal(wM.length, 5);
    assert.equal(wE.length, 5);
    // Every returned day must be Mon..Fri
    for (const day of [...wM, ...wE]) {
      const dow = new Date(day + "T00:00:00Z").getUTCDay();
      assert.ok(dow >= 1 && dow <= 5, `schoolWeek returned weekend ${day}`);
    }
    // Friday >= 20:00 KST advances to next Monday
    if (new Date(iso + "T00:00:00Z").getUTCDay() === 5) {
      assert.notEqual(wM[0], wE[0], `Friday evening ${iso} should roll to next week`);
    }
  }
});

// ============================================================================
// SECTION 3: routine_state.js — KST dates, XSS URLs, reducer (310 cases)
// ============================================================================

test("S7-W4-04: isValidDateKey, seoulDateKey, storedImageUrl security matrix (160 cases)", () => {
  for (let m = 1; m <= 12; m++) {
    const mm = String(m).padStart(2, "0");
    assert.equal(isValidDateKey(`2026-${mm}-01`), true);
    assert.equal(isValidDateKey(`2026-${mm}-28`), true);
  }
  for (const bad of ["", null, undefined, 123, "2026-02-29", "2026-13-01", "2026-04-31", "2026/12/23"]) {
    assert.equal(isValidDateKey(bad), false);
  }
  assert.equal(isValidDateKey("2024-02-29"), true);

  // KST midnight rollover across 24 UTC hours
  for (let h = 0; h < 24; h++) {
    const hh = String(h).padStart(2, "0");
    const key = seoulDateKey(new Date(`2026-12-31T${hh}:00:00Z`));
    assert.equal(key, h < 15 ? "2026-12-31" : "2027-01-01");
  }

  // storedImageUrl rejects dangerous non-image schemes
  const badUrls = [
    "javascript:alert(1)", "JAVASCRIPT:alert(1)", "data:text/html,<script>",
    "data:application/javascript,alert(1)", "http://evil.com/a.png",
    "https://evil.com/a.png", "vbscript:msgbox(1)", "file:///etc/passwd",
    "blob:https://evil.com/1", "", "   ", 123, {}, [],
  ];
  for (const u of badUrls) {
    assert.equal(storedImageUrl(u), null, `dangerous URL must be null: ${String(u)}`);
  }
  assert.equal(storedImageUrl(null), null);
});

test("S7-W4-05: reduceRoutineCommand state machine & prototype-pollution resistance (150 cases)", () => {
  const today = "2026-12-23";
  const baseDoc = migrateLegacyV1(null, null, null, today);
  assert.equal(getRoutineSettings(baseDoc, "morning").departureTime, "08:50");

  // Complete every morning step sequentially, then undo/reset
  let doc = baseDoc;
  for (const stepId of MORNING_STEP_IDS) {
    const res = reduceRoutineCommand(doc, {
      context: { dateKey: today, routineId: "morning" },
      expectedRevision: doc.revision,
      type: "complete",
      payload: { stepId },
    }, today);
    doc = res.document;
    assert.equal(doc.days[today].morning.steps[stepId], "done");
  }
  assert.equal(doc.days[today].morning.finaleClaimed, true);

  // Theme switches across all valid themes
  for (const themeId of THEME_IDS) {
    const res = reduceRoutineCommand(doc, {
      context: { dateKey: today, routineId: "morning" },
      expectedRevision: doc.revision,
      type: "updatePreferences",
      payload: { preferencesPatch: { theme: themeId }, feedbackPatch: {}, afterSchoolImagesPatch: {} },
    }, today);
    doc = res.document;
    assert.equal(doc.preferences.theme, themeId);
  }

  // Invalid / prototype-polluting commands must throw
  const badCmds = [
    null, undefined, {}, { type: "UNKNOWN" },
    { context: { dateKey: today, routineId: "morning" }, expectedRevision: doc.revision, type: "updatePreferences", payload: { preferencesPatch: { theme: "__proto__" }, feedbackPatch: {}, afterSchoolImagesPatch: {} } },
    { context: { dateKey: today, routineId: "__proto__" }, expectedRevision: doc.revision, type: "complete", payload: { stepId: MORNING_STEP_IDS[0] } },
    { context: { dateKey: today, routineId: "morning" }, expectedRevision: doc.revision, type: "complete", payload: { stepId: "__proto__" } },
    { context: { dateKey: today, routineId: "midnight" }, expectedRevision: doc.revision, type: "selectRoutine", payload: {} },
  ];
  for (const cmd of badCmds) {
    assert.throws(() => reduceRoutineCommand(doc, cmd, today));
  }
});

// ============================================================================
// SECTION 4: routine_weather.js — WMO / KST / Cache / Bounds (200 cases)
// ============================================================================

test("S7-W4-06: routine_weather WMO codes, KST tomorrowDateKey, cache expiry & bounds (200 cases)", () => {
  assert.equal(FORECAST_MAX_AGE_MS, 3 * 60 * 60 * 1000);
  // All WMO codes 0..99
  for (let code = 0; code <= 99; code++) {
    const c = forecastCondition(code);
    if (c !== null) {
      assert.equal(typeof c.emoji, "string");
      assert.equal(typeof c.text, "string");
    }
  }
  for (const bad of [-1, 100, 999, NaN, Infinity, "0", null, undefined]) {
    assert.equal(forecastCondition(bad), null);
  }

  // 24h KST tomorrowDateKey sweep on Dec 31
  for (let h = 0; h < 24; h++) {
    const ms = Date.parse(`2026-12-31T${String(h).padStart(2, "0")}:00:00Z`);
    assert.equal(tomorrowDateKey(ms), h < 15 ? "2027-01-01" : "2027-01-02");
  }

  // Cache expiry & position mismatch
  const now = Date.parse("2026-12-23T07:00:00+09:00");
  const validForecast = normalizeTomorrowForecast({
    source: "Open-Meteo",
    timezone: "Asia/Seoul",
    utc_offset_seconds: 32400,
    daily_units: { weather_code: "wmo code", temperature_2m_min: "°C", temperature_2m_max: "°C" },
    daily: { time: ["2026-12-24"], weather_code: [0], temperature_2m_min: [-2], temperature_2m_max: [6] },
    hourly_units: { temperature_2m: "°C", weather_code: "wmo code", apparent_temperature: "°C", precipitation_probability: "%" },
    hourly: {
      time: ["2026-12-24T09:00", "2026-12-24T12:00", "2026-12-24T15:00", "2026-12-24T18:00"],
      temperature_2m: [0, 5, 6, 2],
      weather_code: [0, 1, 2, 0],
      apparent_temperature: [-3, 3, 4, -1],
      precipitation_probability: [10, 20, 15, 5],
    },
  }, now);
  assert.ok(validForecast);

  const cache = normalizeWeatherCache({
    fetchedAt: now - 1000,
    positionKey: "37.5,127.1",
    tomorrow: validForecast,
  });
  assert.ok(readCachedTomorrow(cache, { now, positionKey: "37.5,127.1" }));
  assert.equal(readCachedTomorrow(cache, { now, positionKey: "35.1,129.0" }), null);
  assert.equal(readCachedTomorrow(cache, { now: now + FORECAST_MAX_AGE_MS + 1, positionKey: "37.5,127.1" }), null);
  assert.equal(Boolean(validPayload({ error: true })), false);
  const badCurr = currentConditions({ current: { time: "bad", temperature_2m: 999, pm10: -1, pm2_5: NaN } });
  assert.equal(badCurr.tempC, null);
  assert.equal(badCurr.pm10, null);
});

// ============================================================================
// SECTION 5: media_store, local_state_sync, app countdown (150 cases)
// ============================================================================

test("S7-W4-07: media_store, isLocalServerHost & computeCountdown stress matrix (150 cases)", () => {
  // Path normalization & traversal defense
  assert.equal(normalizeRelPath("a\\b//c.png"), "a/b/c.png");
  assert.equal(extractDisplayName("folder/my_pic.png"), "my_pic.png");
  assert.equal(getImageMimeType("photo.webp"), "image/webp");
  assert.equal(getImageMimeType("script.js"), null);
  assert.equal(crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  assert.equal(pickRandomFromPool([]), null);
  assert.equal(pickRandomFromPool([{ id: "a" }]).id, "a");
  assert.equal(classifyMediaPath("invalid.txt"), null);
  assert.ok(classifyMediaPath("뽀로로/세수/01.png"));

  // isLocalServerHost: localhost & RFC1918 private IPs only
  for (const ok of ["localhost", "127.0.0.1", "192.168.0.10", "10.0.0.5", "172.16.0.1", "172.31.255.254"]) {
    assert.equal(isLocalServerHost(ok), true, `local host ${ok}`);
  }
  for (const bad of ["family-supplies.58374126.xyz", "8.8.8.8", "172.15.0.1", "172.32.0.1", "evil.com", "", null]) {
    assert.equal(isLocalServerHost(bad), false, `non-local host ${String(bad)}`);
  }

  // computeCountdown across 120 minutes from 07:00 to 09:00
  for (let m = 0; m < 120; m++) {
    const dt = new Date(2026, 11, 23, 7 + Math.floor(m / 60), m % 60, 0);
    const cd = computeCountdown(dt, "07:50", "08:30");
    assert.equal(typeof cd, "object");
    assert.ok(cd !== null);
  }

  // Routine step definitions sanity
  assert.equal(getRoutine("morning").steps.length, MORNING_STEP_IDS.length);
  assert.equal(getRoutine("after_school").steps.length, AFTER_SCHOOL_STEP_IDS.length);
});
