// app.js owns fetching and the single weather renderer. This module handles data only.
// @generated:start domain-spec:weather-constants
export const FORECAST_MAX_AGE_MS = 10800000;
export const TOMORROW_HOURS = Object.freeze([9, 12, 15, 18]);
const KST_OFFSET_MS = 32400000;
const CODE_GROUPS = [
  [[0], "☀️", "맑음"],
  [[1, 2], "⛅", "구름 조금"],
  [[3], "☁️", "흐림"],
  [[45, 48], "🌫️", "안개"],
  [[51, 53, 55, 56, 57], "🌧️", "이슬비"],
  [[61, 63, 65, 66, 67], "🌧️", "비"],
  [[71, 73, 75, 77, 85, 86], "❄️", "눈"],
  [[80, 81, 82], "🌦️", "소나기"],
  [[95, 96, 99], "⛈️", "뇌우"],
];
// @generated:end domain-spec:weather-constants
const isPlainObject = value => value !== null && typeof value === "object" && !Array.isArray(value);
const bounded = (value, min, max = Infinity) =>
  Number.isFinite(value) && value >= min && value <= max ? value : null;
const temperature = value => bounded(value, -100, 100);
const weatherCode = value => forecastCondition(value) ? value : null;
const item = (array, index) => Array.isArray(array) && index >= 0 ? array[index] : undefined;
const uniqueIndex = (array, value) => {
  const index = Array.isArray(array) ? array.indexOf(value) : -1;
  return index >= 0 && array.lastIndexOf(value) === index ? index : -1;
};
export const validPayload = payload => isPlainObject(payload) &&
  !payload.error && (payload.timezone === undefined || payload.timezone === "Asia/Seoul") &&
  (payload.utc_offset_seconds === undefined || payload.utc_offset_seconds === 32400) &&
  (payload.source === undefined || payload.source === "Open-Meteo");
// Requests use SI endpoint defaults; omitted metadata keeps legacy responses compatible.
const hasUnit = (units, field, ...allowed) => units?.[field] === undefined || allowed.includes(units[field]);

export function tomorrowDateKey(now = Date.now()) {
  if (typeof now !== "number" && typeof now !== "string" && !(now instanceof Date)) return null;
  if (typeof now === "string" && !now.trim()) return null;
  const instant = now instanceof Date ? now.getTime() : Number(now);
  if (!Number.isFinite(instant)) return null;
  const shifted = instant + KST_OFFSET_MS + 86_400_000;
  const d = new Date(shifted);
  if (!Number.isFinite(d.getTime())) return null;
  const year = d.getUTCFullYear();
  if (year < 1 || year > 9999) return null;
  return d.toISOString().slice(0, 10);
}

export function forecastCondition(code) {
  const match = CODE_GROUPS.find(([codes]) => codes.includes(code));
  return match ? { emoji: match[1], text: match[2] } : null;
}

function normalizeValues(row, date) {
  let min = temperature(row?.min);
  let max = temperature(row?.max);
  if (min !== null && max !== null && min > max) min = max = null;
  const byHour = {};
  const rawByHour = isPlainObject(row?.byHour) ? row.byHour : {};
  for (let hour = 0; hour < 24; hour++) {
    if (Object.hasOwn(rawByHour, hour)) {
      const value = rawByHour[hour];
      byHour[hour] = { tempC: temperature(value?.tempC), weatherCode: weatherCode(value?.weatherCode) };
    }
  }
  return {
    date, code: weatherCode(row?.code), min, max,
    hourly: TOMORROW_HOURS.map((hour, index) =>
      byHour[hour] ? byHour[hour].tempC : temperature(item(row?.hourly, index))),
    byHour,
    commute: Object.fromEntries([9, 16].map(hour => [hour, {
      feelsLike: temperature(row?.commute?.[hour]?.feelsLike),
      rain: bounded(row?.commute?.[hour]?.rain, 0, 100),
    }])),
  };
}

export function normalizeTomorrowForecast(payload, now = Date.now()) {
  return forecastForDate(payload, tomorrowDateKey(now));
}

function forecastForDate(payload, date) {
  if (!date || !validPayload(payload)) return normalizeValues(null, date);
  const daily = payload.daily;
  const index = uniqueIndex(daily?.time, date);
  const byHour = {}, commute = {};
  const hourlyValue = (field, index, unit) => hasUnit(payload.hourly_units, field, unit)
    ? item(payload.hourly?.[field], index) : null;
  for (let hour = 0; hour < 24; hour++) {
    const time = `${date}T${String(hour).padStart(2, "0")}:00`;
    const hourIndex = uniqueIndex(payload.hourly?.time, time);
    if (hourIndex < 0) continue;
    byHour[hour] = {
      tempC: hourlyValue("temperature_2m", hourIndex, "°C"),
      weatherCode: hourlyValue("weather_code", hourIndex, "wmo code"),
    };
    if (hour === 9 || hour === 16) commute[hour] = {
      feelsLike: hourlyValue("apparent_temperature", hourIndex, "°C"),
      rain: hourlyValue("precipitation_probability", hourIndex, "%"),
    };
  }
  return normalizeValues({
    code: hasUnit(payload.daily_units, "weather_code", "wmo code") ? item(daily?.weather_code, index) : null,
    min: hasUnit(payload.daily_units, "temperature_2m_min", "°C") ? item(daily?.temperature_2m_min, index) : null,
    max: hasUnit(payload.daily_units, "temperature_2m_max", "°C") ? item(daily?.temperature_2m_max, index) : null,
    byHour, commute,
  }, date);
}

export function normalizeTodayForecast(payload, date, fetchedAt) {
  const { code, min, max, hourly, commute } = forecastForDate(payload, date);
  const current = currentConditions(payload);
  return {
    date, fetchedAt, source: "Open-Meteo", measuredAt: current.measuredAt,
    tempC: current.tempC, weatherCode: current.weatherCode,
    daily: { date, code, min, max }, hourly, commute,
  };
}

export function currentConditions(payload) {
  const { current, current_units: units } = validPayload(payload) ? payload : {};
  const time = current?.time;
  const measuredAt = typeof time === "string" && /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d$/.test(time)
    ? Date.parse(time + "+09:00") : NaN;
  const concentration = field => hasUnit(units, field, "μg/m³", "µg/m³") ? bounded(current?.[field], 0) : null;
  return {
    measuredAt, pm10: concentration("pm10"), pm25: concentration("pm2_5"),
    tempC: hasUnit(units, "temperature_2m", "°C") ? temperature(current?.temperature_2m) : null,
    weatherCode: hasUnit(units, "weather_code", "wmo code") ? weatherCode(current?.weather_code) : null,
  };
}

// Recheck persisted values independently of the timestamp and location checks at display time.
export function normalizeWeatherCache(cache) {
  if (!cache || typeof cache !== "object" || Array.isArray(cache)) return null;
  const daily = cache.daily?.date === cache.date ? cache.daily : null;
  const { code, min, max, hourly, commute } = normalizeValues({
    code: daily?.code, min: daily?.min, max: daily?.max, hourly: cache.hourly, commute: cache.commute,
  }, cache.date);
  return { ...cache, tempC: temperature(cache.tempC), weatherCode: weatherCode(cache.weatherCode),
    daily: daily && { date: cache.date, code, min, max }, hourly, commute,
    tomorrow: isPlainObject(cache.tomorrow) ? normalizeValues(cache.tomorrow, cache.tomorrow.date) : null };
}

export function normalizeTomorrowAir(payload, now = Date.now()) {
  const date = tomorrowDateKey(now);
  const byHour = {};
  if (!date || !validPayload(payload)) return { date, byHour };
  for (let hour = 0; hour < 24; hour++) {
    const index = uniqueIndex(payload.hourly?.time, `${date}T${String(hour).padStart(2, "0")}:00`);
    if (index < 0) continue;
    const concentration = field => hasUnit(payload.hourly_units, field, "μg/m³", "µg/m³")
      ? bounded(item(payload.hourly?.[field], index), 0) : null;
    byHour[hour] = { pm10: concentration("pm10"), pm25: concentration("pm2_5") };
  }
  return { date, byHour };
}

export function readCachedTomorrow(cache, { now = Date.now(), positionKey } = {}) {
  if (typeof now !== "number" && typeof now !== "string" && !(now instanceof Date)) return null;
  const instant = now instanceof Date ? now.getTime() : Number(now);
  const storedPosition = cache?.positionKey ?? cache?.locationId;
  const targetDate = tomorrowDateKey(instant);
  if (!targetDate || !Number.isFinite(instant) || typeof positionKey !== "string" || !positionKey || storedPosition !== positionKey ||
      (cache?.source !== undefined && cache.source !== "Open-Meteo") ||
      !Number.isFinite(cache?.fetchedAt) || cache.fetchedAt > instant ||
      instant - cache.fetchedAt > FORECAST_MAX_AGE_MS ||
      (cache.expiresAt !== undefined && (!Number.isFinite(cache.expiresAt) || cache.expiresAt < instant)) ||
      cache.tomorrow?.date !== targetDate) return null;
  return {
    source: "Open-Meteo", positionKey, fetchedAt: cache.fetchedAt,
    expiresAt: Math.min(cache.expiresAt ?? Infinity, cache.fetchedAt + FORECAST_MAX_AGE_MS),
    cached: true, tomorrow: normalizeValues(cache.tomorrow, cache.tomorrow.date),
  };
}

export function createRoutineWeatherController({
  now = Date.now, positionKey = "", cache = null, onTargetChange = () => {}, writeCache = () => {},
} = {}) {
  let stored = cache;
  let pending = null;
  let requestId = 0;
  let notifiedKey = "";
  let disposed = false;
  const targetNow = () => ({ date: tomorrowDateKey(now()), positionKey });
  const keyOf = target => JSON.stringify([target.date, target.positionKey]);
  const sameRequest = target => pending && target && target.requestId === pending.requestId;

  function report() {
    const valid = readCachedTomorrow(stored, { now: now(), positionKey });
    return valid ? { ...valid, cached: stored.cached !== false } : null;
  }

  function refresh() {
    if (disposed) return;
    const target = targetNow();
    if (!target.date) return;
    if (!pending && positionKey && notifiedKey !== keyOf(target)) {
      notifiedKey = keyOf(target);
      onTargetChange(Object.freeze({ ...target }));
    }
  }

  function beginRequest() {
    if (disposed) return null;
    const target = targetNow();
    if (!target.date) return null;
    if (pending && keyOf(pending) === keyOf(target)) return pending;
    pending = Object.freeze({ ...target, requestId: ++requestId });
    notifiedKey = keyOf(pending);
    refresh();
    return pending;
  }

  function update(arg = {}) {
    if (disposed || !isPlainObject(arg)) return false;
    const { forecast, fetchedAt = now(), positionKey: receivedPosition = positionKey, target = pending, cached = false } = arg;
    const expected = targetNow();
    if (!expected.date) return false;
    const finished = sameRequest(target);
    // Never let an obsolete request clear a newer request's in-flight marker.
    if (target && (!finished || keyOf(target) !== keyOf(expected))) {
      if (finished) pending = null;
      refresh();
      return false;
    }
    if (finished) pending = null;
    if (typeof positionKey !== "string" || !positionKey || receivedPosition !== positionKey ||
        !Number.isFinite(fetchedAt) || fetchedAt > Number(now()) ||
        Number(now()) - fetchedAt > FORECAST_MAX_AGE_MS ||
        !validPayload(forecast) ||
        (forecast?.tomorrow && forecast.tomorrow.date !== expected.date)) {
      if (stored) stored = { ...stored, cached: true };
      refresh();
      return false;
    }
    const tomorrow = forecast?.tomorrow?.date === expected.date
      ? normalizeValues(forecast.tomorrow, expected.date) : normalizeTomorrowForecast(forecast, now());
    // An error/empty response must not overwrite usable stored data or become a successful lookup.
    const hasValues = [tomorrow.code, tomorrow.min, tomorrow.max, ...tomorrow.hourly,
      ...Object.values(tomorrow.byHour).flatMap(row => [row.tempC, row.weatherCode]),
      ...Object.values(tomorrow.commute).flatMap(row => [row.feelsLike, row.rain])].some(Number.isFinite);
    if (!hasValues) {
      if (stored) stored = { ...stored, cached: true };
      refresh();
      return false;
    }
    if (report() && stored.fetchedAt > fetchedAt) {
      refresh();
      return false;
    }
    const next = {
      source: "Open-Meteo", fetchedAt, expiresAt: fetchedAt + FORECAST_MAX_AGE_MS,
      positionKey, cached, tomorrow,
    };
    stored = next;
    try { writeCache(next); } catch { /* A live forecast remains useful if its cache is unavailable. */ }
    refresh();
    return true;
  }

  function fail(target = pending) {
    if (disposed || (target && !sameRequest(target))) return;
    pending = null;
    if (stored) stored = { ...stored, cached: true };
    refresh();
  }

  return {
    beginRequest, update, fail, refresh, report,
    setRoutine() { refresh(); },
    setPosition(value) { positionKey = value; refresh(); },
    destroy() {
      disposed = true;
      pending = null;
    },
  };
}
