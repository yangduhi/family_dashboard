// One Open-Meteo feed belongs to app.js. This module never fetches or adds listeners.
export const FORECAST_MAX_AGE_MS = 3 * 60 * 60 * 1000;
export const TOMORROW_HOURS = Object.freeze([9, 12, 15, 18]);
const KST_OFFSET_MS = 9 * 60 * 60 * 1000;
const CODE_GROUPS = [
  [[0], "☀️", "맑음"], [[1, 2], "⛅", "구름 조금"], [[3], "☁️", "흐림"],
  [[45, 48], "🌫️", "안개"], [[51, 53, 55, 56, 57], "🌧️", "이슬비"],
  [[61, 63, 65, 66, 67], "🌧️", "비"], [[71, 73, 75, 77, 85, 86], "❄️", "눈"],
  [[80, 81, 82], "🌦️", "소나기"], [[95, 96, 99], "⛈️", "뇌우"],
];
const finite = value => Number.isFinite(value) ? value : null;
const item = (array, index) => Array.isArray(array) && index >= 0 ? array[index] : undefined;

export function tomorrowDateKey(now = Date.now()) {
  return new Date(Number(now) + KST_OFFSET_MS + 86_400_000).toISOString().slice(0, 10);
}

export function forecastCondition(code) {
  const match = CODE_GROUPS.find(([codes]) => codes.includes(code));
  return match ? { emoji: match[1], text: match[2] } : null;
}

function normalizeValues(row, date) {
  let min = finite(row?.min);
  let max = finite(row?.max);
  if (min !== null && max !== null && min > max) min = max = null;
  return {
    date, code: forecastCondition(row?.code) ? row.code : null, min, max,
    hourly: TOMORROW_HOURS.map((_, index) => finite(item(row?.hourly, index))),
  };
}

export function normalizeTomorrowForecast(payload, now = Date.now()) {
  const date = tomorrowDateKey(now);
  const empty = normalizeValues(null, date);
  if (!payload || payload.error || (payload.timezone && payload.timezone !== "Asia/Seoul")) return empty;
  const daily = payload.daily;
  const index = Array.isArray(daily?.time) ? daily.time.indexOf(date) : -1;
  const dailyUnit = field => !payload.daily_units?.[field] || payload.daily_units[field] === "°C";
  const hourlyUnit = !payload.hourly_units?.temperature_2m || payload.hourly_units.temperature_2m === "°C";
  return normalizeValues({
    code: item(daily?.weather_code, index),
    min: dailyUnit("temperature_2m_min") ? item(daily?.temperature_2m_min, index) : null,
    max: dailyUnit("temperature_2m_max") ? item(daily?.temperature_2m_max, index) : null,
    hourly: TOMORROW_HOURS.map(hour => {
      const time = `${date}T${String(hour).padStart(2, "0")}:00`;
      const hourIndex = Array.isArray(payload.hourly?.time) ? payload.hourly.time.indexOf(time) : -1;
      return hourlyUnit ? item(payload.hourly?.temperature_2m, hourIndex) : null;
    }),
  }, date);
}

export function readCachedTomorrow(cache, { now = Date.now(), positionKey } = {}) {
  const instant = Number(now);
  const storedPosition = cache?.positionKey ?? cache?.locationId;
  if (typeof positionKey !== "string" || !positionKey || storedPosition !== positionKey ||
      !Number.isFinite(cache?.fetchedAt) || cache.fetchedAt > instant ||
      instant - cache.fetchedAt > FORECAST_MAX_AGE_MS ||
      (cache.expiresAt !== undefined && (!Number.isFinite(cache.expiresAt) || cache.expiresAt < instant)) ||
      cache.tomorrow?.date !== tomorrowDateKey(instant)) return null;
  return {
    source: "Open-Meteo", positionKey, fetchedAt: cache.fetchedAt,
    expiresAt: Math.min(cache.expiresAt ?? Infinity, cache.fetchedAt + FORECAST_MAX_AGE_MS),
    cached: true, tomorrow: normalizeValues(cache.tomorrow, cache.tomorrow.date),
  };
}

export function ensureTomorrowWeatherSlot(root = document) {
  const zone = root.querySelector(".weather-zone");
  if (!zone) return null;
  let slot = zone.querySelector("#after-school-weather");
  if (!slot) {
    slot = zone.ownerDocument.createElement("div");
    slot.id = "after-school-weather";
    slot.hidden = true;
    zone.append(slot);
  }
  if (!slot.querySelector("[data-forecast-date]")) {
    slot.innerHTML = `<div class="weather-main-row">
      <div class="weather-now">
        <div class="weather-date-line"><time class="weather-date" data-forecast-date></time></div>
        <div class="weather-current">
          <span class="weather-emoji" data-forecast-icon aria-hidden="true"></span>
          <strong class="weather-cond" data-forecast-condition></strong>
        </div>
      </div>
      <section class="weather-hourly" aria-labelledby="after-school-weather-hours-title">
        <h2 id="after-school-weather-hours-title">내일 시간별 기온</h2>
        <div class="hourly-strip">${TOMORROW_HOURS.map(hour => `<div class="hourly-cell"><span>${String(hour).padStart(2, "0")}시</span><strong data-forecast-hour="${hour}">미확인</strong></div>`).join("")}</div>
      </section>
      <section class="weather-tomorrow" aria-labelledby="after-school-range-title">
        <div class="tomorrow-heading"><h2 id="after-school-range-title">하루 기온</h2></div>
        <dl class="tomorrow-range" data-forecast-range>
          <div><dt>최저</dt><dd data-forecast-low></dd></div>
          <div><dt>최고</dt><dd data-forecast-high></dd></div>
        </dl>
      </section>
    </div>
    <div class="weather-footer"><small data-forecast-source></small></div>`;
  }
  return slot;
}

export function renderTomorrowForecast(report, { root = document, now = Date.now(), pending = false } = {}) {
  const slot = ensureTomorrowWeatherSlot(root);
  if (!slot) return;
  const date = tomorrowDateKey(now);
  const valid = report?.tomorrow?.date === date ? report : null;
  const forecast = valid?.tomorrow;
  const dateElement = slot.querySelector("[data-forecast-date]");
  dateElement.dateTime = date;
  dateElement.textContent = `내일 (${new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "long",
  }).format(new Date(`${date}T00:00:00+09:00`))})`;
  const condition = forecastCondition(forecast?.code);
  const hasValues = forecast && [forecast.min, forecast.max, ...forecast.hourly].some(Number.isFinite);
  const icon = slot.querySelector("[data-forecast-icon]");
  icon.hidden = !condition;
  icon.textContent = condition?.emoji ?? "";
  slot.querySelector("[data-forecast-condition]").textContent = condition?.text ??
    (hasValues ? "날씨 미확인" : pending ? "예보 확인 중" : "예보 확인 불가");
  const temperature = value => Number.isFinite(value) ? `${Math.round(value)}°C` : "미확인";
  slot.querySelector("[data-forecast-low]").textContent = temperature(forecast?.min);
  slot.querySelector("[data-forecast-high]").textContent = temperature(forecast?.max);
  for (const [index, hour] of TOMORROW_HOURS.entries()) {
    slot.querySelector(`[data-forecast-hour="${hour}"]`).textContent = temperature(forecast?.hourly?.[index]);
  }
  const timeLabel = value => new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).format(value);
  slot.querySelector("[data-forecast-source]").textContent = valid
    ? `서울 · Open-Meteo · ${valid.cached ? "저장 자료 · " : ""}조회 ${timeLabel(valid.fetchedAt)} KST`
    : "서울 · Open-Meteo · 조회 미확인";
  if (valid) {
    slot.dataset.reportDate = date;
    slot.dataset.reportSource = valid.source;
    slot.dataset.reportPosition = valid.positionKey;
    slot.dataset.reportExpiresAt = String(valid.expiresAt);
  } else {
    for (const key of ["reportDate", "reportSource", "reportPosition", "reportExpiresAt"]) delete slot.dataset[key];
  }
}

export function createRoutineWeatherController({
  root = document, now = Date.now, positionKey = "", cache = null, onTargetChange = () => {}, writeCache = () => {},
} = {}) {
  let routineId = "morning";
  let stored = cache;
  let pending = null;
  let requestId = 0;
  let notifiedKey = "";
  let disposed = false;
  const zone = root?.querySelector(".weather-zone");
  const originalLabel = zone?.getAttribute("aria-label");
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
    const slot = root ? ensureTomorrowWeatherSlot(root) : null;
    if (slot) slot.hidden = routineId !== "after_school";
    if (zone) {
      if (routineId === "after_school") zone.setAttribute("aria-label", "서울 내일 날씨");
      else if (originalLabel === null) zone.removeAttribute("aria-label");
      else zone.setAttribute("aria-label", originalLabel);
    }
    if (root) renderTomorrowForecast(report(), { root, now: now(), pending: !!pending });
    if (!pending && positionKey && notifiedKey !== keyOf(target)) {
      notifiedKey = keyOf(target);
      onTargetChange(Object.freeze({ ...target }));
    }
  }

  function beginRequest() {
    if (disposed) return null;
    if (pending) return pending;
    pending = Object.freeze({ ...targetNow(), requestId: ++requestId });
    notifiedKey = keyOf(pending);
    refresh();
    return pending;
  }

  function update({ forecast, fetchedAt = now(), positionKey: receivedPosition = positionKey, target = pending, cached = false }) {
    if (disposed) return false;
    const expected = targetNow();
    const finished = sameRequest(target);
    // Never let an obsolete request clear a newer request's in-flight marker.
    if (target && (!finished || keyOf(target) !== keyOf(expected))) {
      if (finished) pending = null;
      refresh();
      return false;
    }
    if (finished) pending = null;
    if (receivedPosition !== positionKey || !Number.isFinite(fetchedAt) || fetchedAt > Number(now()) ||
        Number(now()) - fetchedAt > FORECAST_MAX_AGE_MS ||
        (forecast?.tomorrow && forecast.tomorrow.date !== expected.date)) {
      refresh();
      return false;
    }
    const tomorrow = forecast?.tomorrow?.date === expected.date
      ? normalizeValues(forecast.tomorrow, expected.date) : normalizeTomorrowForecast(forecast, now());
    const next = {
      source: "Open-Meteo", fetchedAt, expiresAt: fetchedAt + FORECAST_MAX_AGE_MS,
      positionKey, cached, tomorrow,
    };
    if (!report() || stored.fetchedAt <= fetchedAt) {
      stored = next;
      try { writeCache(next); } catch { /* A live forecast remains useful if its cache is unavailable. */ }
    }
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
    setRoutine(value) { routineId = value; refresh(); },
    setPosition(value) { positionKey = value; refresh(); },
    destroy() {
      disposed = true;
      pending = null;
      const slot = root?.querySelector("#after-school-weather");
      if (slot) slot.hidden = true;
    },
  };
}
