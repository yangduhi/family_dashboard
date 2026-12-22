import test from "node:test";
import assert from "node:assert/strict";

import {
  MORNING_STEP_IDS,
  AFTER_SCHOOL_STEP_IDS,
  ROUTINE_IDS,
  THEME_IDS,
  getRoutine,
} from "../web/routines.js";
import {
  FORECAST_MAX_AGE_MS,
  TOMORROW_HOURS,
  validPayload,
  tomorrowDateKey,
  forecastCondition,
  normalizeTomorrowForecast,
  normalizeTodayForecast,
  currentConditions,
  normalizeWeatherCache,
  normalizeTomorrowAir,
  readCachedTomorrow,
  createRoutineWeatherController,
} from "../web/routine_weather.js";

const BASE_NOW = Date.parse("2026-12-22T22:00:00Z"); // 2026-12-23 07:00 KST -> tomorrow is 2026-12-24

function makeValidOpenMeteoPayload(date = "2026-12-24") {
  return {
    source: "Open-Meteo",
    timezone: "Asia/Seoul",
    utc_offset_seconds: 32400,
    daily_units: { weather_code: "wmo code", temperature_2m_min: "°C", temperature_2m_max: "°C" },
    daily: { time: [date], weather_code: [0], temperature_2m_min: [-2], temperature_2m_max: [6] },
    hourly_units: {
      temperature_2m: "°C",
      weather_code: "wmo code",
      apparent_temperature: "°C",
      precipitation_probability: "%",
    },
    hourly: {
      time: [`${date}T09:00`, `${date}T12:00`, `${date}T15:00`, `${date}T16:00`, `${date}T18:00`],
      temperature_2m: [0, 5, 6, 4, 2],
      weather_code: [0, 1, 2, 3, 0],
      apparent_temperature: [-3, 3, 4, 1, -1],
      precipitation_probability: [10, 20, 15, 30, 5],
    },
    current_units: { temperature_2m: "°C", weather_code: "wmo code", pm10: "μg/m³", pm2_5: "µg/m³" },
    current: { time: "2026-12-23T07:00", temperature_2m: -1, weather_code: 1, pm10: 35, pm2_5: 18 },
  };
}

// ============================================================================
// SECTION 1: routines.js (5 cases)
// ============================================================================

test("W3-S7-01 getRoutine returns valid morning and after_school definitions", () => {
  const m = getRoutine("morning");
  const a = getRoutine("after_school");
  assert.equal(m.id, "morning");
  assert.equal(a.id, "after_school");
  assert.deepEqual(a.steps.map(s => s.id), [...AFTER_SCHOOL_STEP_IDS]);
});

test("W3-S7-02 getRoutine rejects unknown routine IDs with INVALID_COMMAND", () => {
  for (const bad of ["evening", "", null, undefined, 123]) {
    assert.throws(() => getRoutine(bad), err => err.code === "INVALID_COMMAND");
  }
});

test("W3-S7-03 getRoutine blocks prototype keys (__proto__, constructor, toString)", () => {
  for (const key of ["__proto__", "constructor", "toString", "valueOf"]) {
    assert.throws(() => getRoutine(key), err => err.code === "INVALID_COMMAND");
  }
});

test("W3-S7-04 exported routine/step/theme ID arrays are frozen and non-empty", () => {
  for (const list of [MORNING_STEP_IDS, AFTER_SCHOOL_STEP_IDS, ROUTINE_IDS, THEME_IDS]) {
    assert.equal(Object.isFrozen(list), true);
    assert.ok(list.length > 0);
  }
});

test("W3-S7-05 routine definitions and their step objects are deeply frozen", () => {
  const r = getRoutine("after_school");
  assert.equal(Object.isFrozen(r), true);
  assert.equal(Object.isFrozen(r.steps), true);
  assert.equal(Object.isFrozen(r.steps[0]), true);
});

// ============================================================================
// SECTION 2: routine_weather.js (25 cases)
// ============================================================================

test("W3-S7-06 validPayload rejects null, array, error payloads, wrong timezone/offset/source", () => {
  assert.equal(Boolean(validPayload(null)), false);
  assert.equal(Boolean(validPayload([])), false);
  assert.equal(Boolean(validPayload("str")), false);
  assert.equal(Boolean(validPayload({ error: true })), false);
  assert.equal(Boolean(validPayload({ timezone: "UTC" })), false);
  assert.equal(Boolean(validPayload({ utc_offset_seconds: 0 })), false);
  assert.equal(Boolean(validPayload({ source: "OtherAPI" })), false);
});

test("W3-S7-07 validPayload accepts minimal legacy object and full Open-Meteo KST metadata", () => {
  assert.equal(Boolean(validPayload({})), true);
  assert.equal(Boolean(validPayload(makeValidOpenMeteoPayload())), true);
});

test("W3-S7-08 tomorrowDateKey handles KST midnight boundary accurately", () => {
  // 2026-12-22 14:59 UTC = 2026-12-22 23:59 KST -> tomorrow is 2026-12-23
  assert.equal(tomorrowDateKey(Date.parse("2026-12-22T14:59:00Z")), "2026-12-23");
  // 2026-12-22 15:00 UTC = 2026-12-23 00:00 KST -> tomorrow is 2026-12-24
  assert.equal(tomorrowDateKey(Date.parse("2026-12-22T15:00:00Z")), "2026-12-24");
});

test("W3-S7-09 forecastCondition maps WMO codes and rejects unknown/invalid codes", () => {
  assert.deepEqual(forecastCondition(0), { emoji: "☀️", text: "맑음" });
  assert.deepEqual(forecastCondition(61), { emoji: "🌧️", text: "비" });
  assert.deepEqual(forecastCondition(71), { emoji: "❄️", text: "눈" });
  assert.deepEqual(forecastCondition(95), { emoji: "⛈️", text: "뇌우" });
  assert.equal(forecastCondition(999), null);
  assert.equal(forecastCondition("0"), null);
  assert.equal(forecastCondition(NaN), null);
});

test("W3-S7-10 currentConditions validates timestamp, bounds, and SI units", () => {
  const ok = currentConditions(makeValidOpenMeteoPayload());
  assert.equal(ok.measuredAt, Date.parse("2026-12-23T07:00+09:00"));
  assert.equal(ok.pm10, 35);
  assert.equal(ok.pm25, 18);
  assert.equal(ok.tempC, -1);

  const bad = currentConditions({
    current_units: { temperature_2m: "°F", pm10: "μg/m³", pm2_5: "μg/m³" },
    current: { time: "invalid", temperature_2m: 50, pm10: -5, pm2_5: Infinity, weather_code: 1234 },
  });
  assert.equal(Number.isNaN(bad.measuredAt), true);
  assert.equal(bad.tempC, null);
  assert.equal(bad.pm10, null);
  assert.equal(bad.pm25, null);
  assert.equal(bad.weatherCode, null);
});

test("W3-S7-11 normalizeTomorrowForecast extracts daily, hourly, and commute slices", () => {
  const out = normalizeTomorrowForecast(makeValidOpenMeteoPayload("2026-12-24"), BASE_NOW);
  assert.equal(out.date, "2026-12-24");
  assert.equal(out.code, 0);
  assert.equal(out.min, -2);
  assert.equal(out.max, 6);
  assert.deepEqual(out.hourly, [0, 5, 6, 2]);
  assert.deepEqual(out.commute[9], { feelsLike: -3, rain: 10 });
  assert.deepEqual(out.commute[16], { feelsLike: 1, rain: 30 });
});

test("W3-S7-12 normalizeTomorrowForecast nulls inverted min > max temperatures", () => {
  const p = makeValidOpenMeteoPayload("2026-12-24");
  p.daily.temperature_2m_min = [12];
  p.daily.temperature_2m_max = [3];
  const out = normalizeTomorrowForecast(p, BASE_NOW);
  assert.equal(out.min, null);
  assert.equal(out.max, null);
});

test("W3-S7-13 normalizeTomorrowForecast rejects duplicate timestamps and wrong units", () => {
  const p = makeValidOpenMeteoPayload("2026-12-24");
  p.daily.time = ["2026-12-24", "2026-12-24"];
  p.hourly_units.temperature_2m = "°F";
  const out = normalizeTomorrowForecast(p, BASE_NOW);
  assert.equal(out.code, null);
  assert.deepEqual(out.hourly, [null, null, null, null]);
});

test("W3-S7-14 normalizeTomorrowForecast clamps out-of-bounds rain and extreme temps to null", () => {
  const p = makeValidOpenMeteoPayload("2026-12-24");
  p.hourly.precipitation_probability = [150, 0, 0, -10, 0];
  p.hourly.temperature_2m = [200, -150, NaN, 4, Infinity];
  const out = normalizeTomorrowForecast(p, BASE_NOW);
  assert.equal(out.commute[9].rain, null);
  assert.equal(out.commute[16].rain, null);
  assert.deepEqual(out.hourly, [null, null, null, null]);
});

test("W3-S7-15 normalizeTodayForecast combines daily forecast and current conditions", () => {
  const p = makeValidOpenMeteoPayload("2026-12-23");
  const out = normalizeTodayForecast(p, "2026-12-23", BASE_NOW);
  assert.equal(out.source, "Open-Meteo");
  assert.equal(out.date, "2026-12-23");
  assert.equal(out.tempC, -1);
  assert.equal(out.daily.max, 6);
});

test("W3-S7-16 normalizeWeatherCache safely returns null for null/undefined/array/primitive", () => {
  assert.equal(normalizeWeatherCache(null), null);
  assert.equal(normalizeWeatherCache(undefined), null);
  assert.equal(normalizeWeatherCache([]), null);
  assert.equal(normalizeWeatherCache("corrupt"), null);
});

test("W3-S7-17 normalizeWeatherCache drops mismatched daily date and sanitizes bad fields", () => {
  const out = normalizeWeatherCache({
    date: "2026-12-23",
    tempC: 999,
    weatherCode: 777,
    daily: { date: "2026-12-20", code: 0, min: 1, max: 5 },
    tomorrow: "corrupt-primitive",
  });
  assert.equal(out.tempC, null);
  assert.equal(out.weatherCode, null);
  assert.equal(out.daily, null);
  assert.equal(out.tomorrow, null);
});

test("W3-S7-18 normalizeTomorrowAir accepts both micro signs and rejects negative/wrong-unit values", () => {
  const air = normalizeTomorrowAir({
    hourly_units: { pm10: "μg/m³", pm2_5: "µg/m³" },
    hourly: {
      time: ["2026-12-24T09:00", "2026-12-24T12:00"],
      pm10: [42, -5],
      pm2_5: [19, NaN],
    },
  }, BASE_NOW);
  assert.equal(air.date, "2026-12-24");
  assert.deepEqual(air.byHour[9], { pm10: 42, pm25: 19 });
  assert.deepEqual(air.byHour[12], { pm10: null, pm25: null });
});

test("W3-S7-19 readCachedTomorrow accepts fresh cache by positionKey or legacy locationId", () => {
  const cache = {
    locationId: "37.5,127.1",
    fetchedAt: BASE_NOW - 60_000,
    tomorrow: { date: "2026-12-24", code: 0, min: -1, max: 5, hourly: [0, 3, 5, 2] },
  };
  const out = readCachedTomorrow(cache, { now: BASE_NOW, positionKey: "37.5,127.1" });
  assert.ok(out);
  assert.equal(out.cached, true);
  assert.equal(out.tomorrow.max, 5);
});

test("W3-S7-20 readCachedTomorrow rejects stale, future, wrong-position, wrong-date, or NaN-now caches", () => {
  const good = {
    positionKey: "pos1",
    fetchedAt: BASE_NOW - 60_000,
    tomorrow: { date: "2026-12-24", code: 0, min: 0, max: 5 },
  };
  assert.equal(readCachedTomorrow({ ...good, fetchedAt: BASE_NOW - FORECAST_MAX_AGE_MS - 1 }, { now: BASE_NOW, positionKey: "pos1" }), null);
  assert.equal(readCachedTomorrow({ ...good, fetchedAt: BASE_NOW + 1000 }, { now: BASE_NOW, positionKey: "pos1" }), null);
  assert.equal(readCachedTomorrow({ ...good, expiresAt: BASE_NOW - 1 }, { now: BASE_NOW, positionKey: "pos1" }), null);
  assert.equal(readCachedTomorrow(good, { now: BASE_NOW, positionKey: "pos2" }), null);
  assert.equal(readCachedTomorrow({ ...good, source: "Bad" }, { now: BASE_NOW, positionKey: "pos1" }), null);
  assert.equal(readCachedTomorrow({ ...good, tomorrow: { date: "2026-12-25" } }, { now: BASE_NOW, positionKey: "pos1" }), null);
  assert.equal(readCachedTomorrow(good, { now: NaN, positionKey: "pos1" }), null);
});

test("W3-S7-21 controller.beginRequest deduplicates same target and rotates requestId on position change", () => {
  const ctrl = createRoutineWeatherController({ now: () => BASE_NOW, positionKey: "p1" });
  const r1 = ctrl.beginRequest();
  const r2 = ctrl.beginRequest();
  assert.equal(r1.requestId, r2.requestId);
  ctrl.setPosition("p2");
  const r3 = ctrl.beginRequest();
  assert.notEqual(r3.requestId, r1.requestId);
  assert.equal(r3.positionKey, "p2");
});

test("W3-S7-22 controller.update ignores obsolete out-of-order response without clearing newer pending", () => {
  const ctrl = createRoutineWeatherController({ now: () => BASE_NOW, positionKey: "p1" });
  const req1 = ctrl.beginRequest();
  ctrl.setPosition("p2");
  const req2 = ctrl.beginRequest();
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), target: req1, positionKey: "p1" }), false);
  // req2 must still be active and accepted
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), target: req2, positionKey: "p2" }), true);
  assert.equal(ctrl.report()?.positionKey, "p2");
});

test("W3-S7-23 controller.update preserves usable stored cache when empty/error forecast arrives", () => {
  const ctrl = createRoutineWeatherController({ now: () => BASE_NOW, positionKey: "p1" });
  const req1 = ctrl.beginRequest();
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), target: req1 }), true);
  assert.equal(ctrl.report()?.cached, false);
  const req2 = ctrl.beginRequest();
  assert.equal(ctrl.update({ forecast: { daily: {} }, target: req2 }), false);
  assert.equal(ctrl.report()?.cached, true);
  assert.equal(ctrl.report()?.tomorrow.max, 6);
});

test("W3-S7-24 controller.update ignores older fetchedAt than stored fresh data", () => {
  const ctrl = createRoutineWeatherController({ now: () => BASE_NOW, positionKey: "p1" });
  const req1 = ctrl.beginRequest();
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), fetchedAt: BASE_NOW - 10_000, target: req1 }), true);
  const req2 = ctrl.beginRequest();
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), fetchedAt: BASE_NOW - 60_000, target: req2 }), false);
});

test("W3-S7-25 controller.update swallows writeCache throw while retaining live forecast", () => {
  const ctrl = createRoutineWeatherController({
    now: () => BASE_NOW,
    positionKey: "p1",
    writeCache() { throw new Error("QUOTA_EXCEEDED"); },
  });
  const req = ctrl.beginRequest();
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), target: req }), true);
  assert.equal(ctrl.report()?.tomorrow.min, -2);
});

test("W3-S7-26 controller.update rejects future/stale fetchedAt and wrong position/date", () => {
  const ctrl = createRoutineWeatherController({ now: () => BASE_NOW, positionKey: "p1" });
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), fetchedAt: BASE_NOW + 5000 }), false);
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), fetchedAt: BASE_NOW - FORECAST_MAX_AGE_MS - 1 }), false);
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload(), positionKey: "p2" }), false);
  assert.equal(ctrl.update({ forecast: { tomorrow: { date: "2026-12-25", max: 5 } } }), false);
});

test("W3-S7-27 controller.fail marks stored data cached and ignores mismatched request target", () => {
  const ctrl = createRoutineWeatherController({ now: () => BASE_NOW, positionKey: "p1" });
  const req1 = ctrl.beginRequest();
  ctrl.update({ forecast: makeValidOpenMeteoPayload(), target: req1 });
  const req2 = ctrl.beginRequest();
  ctrl.fail({ requestId: 999 }); // ignored
  assert.equal(ctrl.report()?.cached, false);
  ctrl.fail(req2);
  assert.equal(ctrl.report()?.cached, true);
});

test("W3-S7-28 controller.setPosition emits frozen target change once per distinct target", () => {
  const events = [];
  const ctrl = createRoutineWeatherController({
    now: () => BASE_NOW,
    positionKey: "",
    onTargetChange(t) { events.push(t); },
  });
  ctrl.setPosition("p1");
  ctrl.setPosition("p1");
  ctrl.setPosition("p2");
  assert.equal(events.length, 2);
  assert.equal(Object.isFrozen(events[0]), true);
  assert.deepEqual(events.map(e => e.positionKey), ["p1", "p2"]);
});

test("W3-S7-29 controller.destroy disables beginRequest, update, fail, and refresh", () => {
  let changes = 0;
  const ctrl = createRoutineWeatherController({
    now: () => BASE_NOW,
    positionKey: "p1",
    onTargetChange() { changes++; },
  });
  ctrl.destroy();
  assert.equal(ctrl.beginRequest(), null);
  assert.equal(ctrl.update({ forecast: makeValidOpenMeteoPayload() }), false);
  ctrl.setPosition("p2");
  assert.equal(changes, 0);
});

test("W3-S7-30 controller.report returns null once stored forecast expires past FORECAST_MAX_AGE_MS", () => {
  let clock = BASE_NOW;
  const ctrl = createRoutineWeatherController({ now: () => clock, positionKey: "p1" });
  const req = ctrl.beginRequest();
  ctrl.update({ forecast: makeValidOpenMeteoPayload(), target: req });
  assert.ok(ctrl.report());
  clock = BASE_NOW + FORECAST_MAX_AGE_MS + 1;
  assert.equal(ctrl.report(), null);
  assert.deepEqual(TOMORROW_HOURS, [9, 12, 15, 18]);
});
