const kst = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul", dateStyle: "short" });
const clock = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const states = { READY: "준비물 있음", EMPTY: "준비물 없음", NEEDS_REVIEW: "확인 필요", AUTH_REQUIRED: "키즈노트 재인증 필요", PENDING: "갱신 대기" };
// @generated:start domain-spec:supplies-constants
const deadlines = new Set(["PENDING", "ON_TIME", "LATE", "MISSED"]);
const blockers = new Set(["DAILY_LIVE_DISABLED", "RELEASE_APPROVAL_MISSING", "LOGIN_PROOF_MISSING", "SOURCE_PROOF_MISSING", "SOURCE_PROOF_UNVERIFIED", "DAILY_CHECK_FAILED"]);
const EVENING_PREVIEW_HOUR_KST = 20;
const MAX_SUPPLIES_ITEMS = 200;
const MAX_BULLETINS = 20;
const MAX_PREPARATIONS = 25;
// @generated:end domain-spec:supplies-constants
const sources = { report: "알림장", notice: "공지", calendar: "월간행사표" };
const ready = (state) => state === "READY" || state === "EMPTY";
const date = (value) => {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value) || Number(value.slice(0, 4)) < 1) return false;
  const parsed = new Date(value + "T00:00:00Z");
  return Number.isFinite(parsed.valueOf()) && parsed.toISOString().startsWith(value);
};
const stamp = (value) => typeof value === "string" &&
  /^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/i.test(value) &&
  date(value.slice(0, 10)) && Number.isFinite(Date.parse(value));
const PROTECTED_TEXT = /(?:https?:|www\.|mailto:|[\w.+-]+@[\w.-]+|(?:\+82[- ]?0?|0)\d{1,2}[- ]?\d{3,4}[- ]?\d{4}|[<>]|\p{Cc}|\p{Cf})/iu;
const text = (value, maximum, minimum = 1) => typeof value === "string" &&
  [...value].length >= minimum && [...value].length <= maximum && (minimum === 0 || value.trim().length > 0) &&
  !PROTECTED_TEXT.test(value);
const nullableText = (value, maximum) => value === null || text(value, maximum);
const reason = value => value === null || (typeof value === "string" && /^[A-Z][A-Z0-9_]{0,63}$/.test(value));
const calendarAudiences = {
  AGE_ONE: "만 1세 전용", INCLUDES_ONE: "만 1세 포함", SHARED: "전체 공통", OTHER: "다른 연령", UNCONFIRMED: "대상 미확인",
};
const hasOnlyKeys = (value, keys) => value !== null && typeof value === "object" && !Array.isArray(value) &&
  Object.keys(value).every(key => keys.includes(key));

function calendarMonthFor(targetDate, offset) {
  const day = new Date(targetDate.slice(0, 7) + "-01T00:00:00Z");
  day.setUTCMonth(day.getUTCMonth() + offset);
  return day.toISOString().slice(0, 7);
}

function validPreparations(items) {
  if (!Array.isArray(items) || items.length < 1 || items.length > MAX_PREPARATIONS) return false;
  const seen = new Set();
  for (const item of items) {
    if (!hasOnlyKeys(item, ["label", "dueDate"]) || !text(item.label, 160) ||
        (Object.hasOwn(item, "dueDate") && !date(item.dueDate))) return false;
    const key = JSON.stringify([item.label, item.dueDate]);
    if (seen.has(key)) return false;
    seen.add(key);
  }
  return true;
}

export function validateMonthlyCalendar(calendar, targetDate, monthOffset = 0) {
  if (!date(targetDate) || ![0, 1].includes(monthOffset) || !hasOnlyKeys(calendar, ["month", "status", "events"]) ||
      calendar.month !== calendarMonthFor(targetDate, monthOffset) || !["AVAILABLE", "NEEDS_REVIEW", "PENDING"].includes(calendar.status) ||
      !Array.isArray(calendar.events) || (calendar.status === "PENDING" && calendar.events.length)) return false;
  return calendar.events.every(row => hasOnlyKeys(row, ["date", "title", "audience", "time", "preparations", "ageOneParticipation"]) &&
    date(row.date) && row.date.startsWith(calendar.month + "-") &&
    text(row.title, 160) &&
    typeof row.audience === "string" && Object.hasOwn(calendarAudiences, row.audience) &&
    (!Object.hasOwn(row, "preparations") || validPreparations(row.preparations)) &&
    (!Object.hasOwn(row, "ageOneParticipation") || (row.ageOneParticipation === "CONFIRMED" && row.audience !== "OTHER")) &&
    (!Object.hasOwn(row, "time") || (typeof row.time === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(row.time))));
}
const bulletinStatuses = { VERIFIED: "확인됨", REVIEW_REQUIRED: "확인 필요" };
const bulletinLists = {
  PREPARATION: "kidsnote-upcoming-list",
  EVENT: "kidsnote-events-list",
  INFORMATION: "kidsnote-information-list",
};
function validBulletin(row) {
  return hasOnlyKeys(row, ["kind", "status", "date", "sourceDate", "title", "detail"]) &&
    Object.hasOwn(bulletinStatuses, row.status) && Object.hasOwn(bulletinLists, row.kind) &&
    (row.date === null || date(row.date)) && date(row.sourceDate) &&
    text(row.title, 160) && text(row.detail, 400, 0);
}
const seoulHour = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Seoul", hour: "2-digit", hourCycle: "h23",
});
function nextIsoDate(value) {
  return new Date(Date.parse(value + "T00:00:00Z") + 86400_000).toISOString().slice(0, 10);
}
function expectedBoardDate(nowMs) {
  const d = new Date(nowMs);
  const day = kst.format(d);
  return Number(seoulHour.format(d)) >= EVENING_PREVIEW_HOUR_KST ? nextIsoDate(day) : day;
}
function isValidTargetDateForServerTime(targetDate, serverMs) {
  const d = new Date(serverMs);
  const day = kst.format(d);
  if (targetDate === day) return true;
  return Number(seoulHour.format(d)) >= EVENING_PREVIEW_HOUR_KST && targetDate === nextIsoDate(day);
}

export function validateSupplies(data) {
  // These response fields belong to the private shell's injected, validated overlay.
  const familyKeys = typeof validFamilyActionPayload === "function" ?
    ["verifiedActions", "heldItems", "components", "classificationFingerprint", "decisionSchemaVersion"] : [];
  if (!hasOnlyKeys(data, ["schemaVersion", "targetDate", "serverNow", "evaluatedAt", "checkedAt", "publishedAt",
    "state", "deadlineState", "items", "reasonCode", "latestAttempt", "complete", "bulletins", "weekPreparations",
    "monthlyCalendar", "nextMonthlyCalendar", "guardianConfirmation", "dailyAssessment", ...familyKeys]) ||
      data.schemaVersion !== 1 || !date(data.targetDate) || !stamp(data.serverNow) ||
      !isValidTargetDateForServerTime(data.targetDate, Date.parse(data.serverNow)) || !Object.hasOwn(states, data.state) ||
      !deadlines.has(data.deadlineState) || data.complete !== ready(data.state) ||
      !stamp(data.evaluatedAt) || Date.parse(data.evaluatedAt) > Date.parse(data.serverNow) || !reason(data.reasonCode) ||
      ![data.checkedAt, data.publishedAt].every((value) => value === null || stamp(value)) ||
      !Array.isArray(data.items) || data.items.length > MAX_SUPPLIES_ITEMS) return false;
  if (ready(data.state) && (!data.checkedAt || !data.publishedAt)) return false;
  const prevTargetDate = new Date(Date.parse(data.targetDate + "T00:00:00Z") - 86400_000).toISOString().slice(0, 10);
  const eveningWindowStart = Date.parse(prevTargetDate + "T20:00:00+09:00");
  const isFreshForTargetDate = (value) => {
    const ms = Date.parse(value);
    const day = kst.format(new Date(ms));
    return ms >= eveningWindowStart && day <= data.targetDate;
  };
  if ([data.checkedAt, data.publishedAt].some(value => value &&
      (Date.parse(value) > Date.parse(data.serverNow) || (data.complete && !isFreshForTargetDate(value)))) ||
      (data.checkedAt && data.publishedAt && Date.parse(data.checkedAt) > Date.parse(data.publishedAt))) return false;
  if (data.latestAttempt !== null) {
    const attempt = data.latestAttempt;
    if (!hasOnlyKeys(attempt, ["status", "reasonCode", "startedAt", "finishedAt"]) ||
        !["RUNNING", "SUCCEEDED", "FAILED"].includes(attempt.status) || !reason(attempt.reasonCode) ||
        !stamp(attempt.startedAt) || Date.parse(attempt.startedAt) > Date.parse(data.serverNow) ||
        !(attempt.finishedAt === null || stamp(attempt.finishedAt)) ||
        (attempt.finishedAt && (Date.parse(attempt.finishedAt) < Date.parse(attempt.startedAt) ||
          Date.parse(attempt.finishedAt) > Date.parse(data.serverNow)))) return false;
  }
  if (data.state === "READY" ? data.items.length === 0 : data.state !== "NEEDS_REVIEW" && data.items.length > 0) return false;
  if (data.guardianConfirmation !== undefined && (!hasOnlyKeys(data.guardianConfirmation, ["source", "sourceDate"]) ||
      data.guardianConfirmation.source !== "GUARDIAN" || !date(data.guardianConfirmation.sourceDate) ||
      data.guardianConfirmation.sourceDate > data.targetDate || !["NEEDS_REVIEW", "PENDING"].includes(data.state) || data.complete || data.items.length)) return false;
  if (data.dailyAssessment !== undefined) {
    const assessment = data.dailyAssessment;
    const issueKeys = ["unread", "detailUnverified", "attachmentUnverified", "instructionsUnverified"];
    if (!hasOnlyKeys(assessment, ["blockers", "documentIssues"]) || !Array.isArray(assessment.blockers) ||
        !assessment.blockers.every(code => blockers.has(code)) || new Set(assessment.blockers).size !== assessment.blockers.length ||
        !hasOnlyKeys(assessment.documentIssues, issueKeys) ||
        !issueKeys.every(key => Number.isSafeInteger(assessment.documentIssues[key]) && assessment.documentIssues[key] >= 0) ||
        (data.state === "EMPTY" && (assessment.blockers.length || issueKeys.some(key => assessment.documentIssues[key] > 0)))) return false;
  }
  if (data.bulletins !== undefined && (!Array.isArray(data.bulletins) || data.bulletins.length > MAX_BULLETINS ||
      !data.bulletins.every(row => validBulletin(row) && row.sourceDate <= data.targetDate))) return false;
  if (data.weekPreparations !== undefined && (!Array.isArray(data.weekPreparations) ||
      !data.weekPreparations.every(row => validBulletin(row) && row.kind === "PREPARATION" && row.date &&
        row.sourceDate <= data.targetDate))) return false;
  if (data.state === "EMPTY" || data.guardianConfirmation) {
    const explicitToday = [...data.bulletins ?? [], ...data.weekPreparations ?? []].some(row =>
      row.kind === "PREPARATION" && row.status === "VERIFIED" && row.date === data.targetDate &&
      !row.detail.startsWith("예정 · 당일 재확인"));
    const calendarToday = [data.monthlyCalendar, data.nextMonthlyCalendar].some((calendar, offset) =>
      validateMonthlyCalendar(calendar, data.targetDate, offset) && calendar.events.some(event =>
        includesAgeOne(event) && event.preparations?.some(item => item.dueDate === data.targetDate)));
    if (explicitToday || calendarToday) return false;
  }
  return data.items.every((item) => hasOnlyKeys(item, ["label", "quantity", "condition", "applicableDate", "sourceType", "sourceDate", "sourceRef"]) &&
    text(item.label, 200) &&
    (nullableText(item.quantity, 80) || (Number.isFinite(item.quantity) && item.quantity > 0)) &&
    nullableText(item.condition, 1000) && item.applicableDate === data.targetDate &&
    Object.hasOwn(sources, item.sourceType) && date(item.sourceDate) && item.sourceDate <= data.targetDate &&
    typeof item.sourceRef === "string" && /^src-[A-Za-z0-9_-]{1,110}$/.test(item.sourceRef));
}

function labelFor(data, mode) {
  if (mode === "auth") return "가족 보드 로그인 필요";
  if (mode === "checking") return "갱신 대기";
  if (mode === "connect") return "확인 필요 · 연결 후 확인";
  if (!data || (data.state === "PENDING" && data.deadlineState === "MISSED")) return "확인 필요";
  if (data.guardianConfirmation) return "준비물 없음 (보호자 확인)";
  if (data.state === "READY" && !data.items.length) return "표시할 필수 준비물 없음";
  return states[data.state];
}

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

// targetDate and serverTime refer to the same Seoul day (or D+1 evening preview after 20:00 KST).
export function schoolWeek(targetDate, serverTime) {
  if (!date(targetDate)) return [];
  if (typeof serverTime !== "number" && typeof serverTime !== "string" && !(serverTime instanceof Date)) return [];
  const instant = serverTime instanceof Date ? serverTime.getTime() : Number(serverTime);
  if (!Number.isFinite(instant)) return [];
  const day = new Date(targetDate + "T00:00:00Z");
  const mondayOffset = (day.getUTCDay() + 6) % 7;
  const nextWeek = mondayOffset >= 5 ||
    (mondayOffset === 4 && Number(seoulHour.format(instant)) >= EVENING_PREVIEW_HOUR_KST);
  day.setUTCDate(day.getUTCDate() - mondayOffset + (nextWeek ? 7 : 0));
  return Array.from({ length: 5 }, () => {
    const value = day.toISOString().slice(0, 10);
    day.setUTCDate(day.getUTCDate() + 1);
    return value;
  });
}

const weekday = new Intl.DateTimeFormat("ko-KR", { timeZone: "UTC", weekday: "short" });
const fullDate = new Intl.DateTimeFormat("ko-KR", { timeZone: "UTC", dateStyle: "full" });
function dayLabel(value) {
  return value.slice(5).replace("-", "/") + " (" + weekday.format(new Date(value + "T00:00:00Z")) + ")";
}

function preparationList(event) {
  const list = document.createElement("ul");
  list.className = "activity-preparations";
  list.setAttribute("aria-label", event.title + "에 사용할 준비물");
  for (const item of event.preparations) {
    const line = textElement("li", item.label);
    line.append(textElement("small", item.dueDate ? "제출일 " + item.dueDate : "사용 예정 · 제출일 미확인"));
    list.append(line);
  }
  return list;
}

function audienceLabel(event) {
  const audience = calendarAudiences[event.audience];
  return event.ageOneParticipation === "CONFIRMED" ? audience + " · 1세 참여 확인" : audience;
}

function includesAgeOne(event) {
  return event.audience !== "OTHER" && (["AGE_ONE", "INCLUDES_ONE", "SHARED"].includes(event.audience) ||
    event.ageOneParticipation === "CONFIRMED");
}

const routineSupply = /원복|운동화|개인(?:용)?\s*물병/u;
const listSeparator = /[,，、/·;+\n]|\s+(?:및|그리고)\s+|(?<=원복|운동화|물병)[과와]\s*|[과와]\s*(?=원복|운동화|개인(?:용)?\s*물병)/u;
function requiredSupplyText(value) {
  const normalized = value.normalize("NFKC");
  if (!routineSupply.test(normalized)) return value;
  return normalized.split(listSeparator)
    .map(part => part.trim()).filter(part => part && !routineSupply.test(part)).join(", ");
}

// Apply the household rule once, after validating the source response.
export function familySupplies(data) {
  data.items = data.reasonCode === "PLANNED_RECHECK_PENDING" ? [] : data.items.flatMap(item => {
    const label = requiredSupplyText(item.label);
    // A condition or quantity cannot be discarded without changing the instruction.
    if (!label || routineSupply.test(item.condition ?? "") || routineSupply.test(item.quantity ?? "")) return [];
    return [{...item, label}];
  });
  function preparationRow(row) {
    if (row.kind !== "PREPARATION") return [row];
    if (row.status !== "VERIFIED" || !row.date || row.sourceDate > data.targetDate ||
        row.detail.startsWith("예정 · 당일 재확인")) return [];
    const title = requiredSupplyText(row.title);
    const detail = requiredSupplyText(row.detail);
    return title && (!row.detail || detail) ? [{...row, title, detail}] : [];
  }
  if (data.bulletins) data.bulletins = data.bulletins.flatMap(preparationRow);
  if (data.weekPreparations) data.weekPreparations = data.weekPreparations.flatMap(preparationRow);
  for (const calendar of [data.monthlyCalendar, data.nextMonthlyCalendar]) {
    for (const event of calendar?.events ?? []) {
      if (!event.preparations) continue;
      event.preparations = event.preparations.flatMap(item => {
        const label = requiredSupplyText(item.label);
        return label ? [{...item, label}] : [];
      });
      if (!event.preparations.length) delete event.preparations;
    }
  }
  return data;
}

function weekDayCell(value, data, rows, activities) {
  const today = value === data.targetDate;
  const cell = document.createElement("li");
  const header = document.createElement("div");
  const time = textElement("time", dayLabel(value));
  time.dateTime = value;
  header.append(time);
  if (today) {
    time.setAttribute("aria-current", "date");
    header.append(textElement("span", "오늘", "week-today"));
  }
  cell.append(header);
  let hasSupplies = false;
  const addSupply = (label, detail) => {
    hasSupplies = true;
    cell.append(textElement("strong", label));
    if (detail) cell.append(textElement("small", detail));
  };
  for (const item of today ? data.items : []) {
    addSupply([item.label, item.quantity].filter(Boolean).join(" "), item.condition);
  }
  for (const row of rows) {
    addSupply(row.title, row.detail);
  }
  for (const event of activities) {
    const labels = event.preparations.filter(item => item.dueDate === value)
      .map(item => item.label);
    if (!labels.length) continue;
    hasSupplies = true;
    const section = document.createElement("section");
    section.className = "week-activity";
    const heading = [requiredSupplyText(event.title), "준비물 제출"].filter(Boolean).join(" ");
    section.append(textElement("strong", heading), textElement("small", audienceLabel(event)));
    for (const label of labels) section.append(textElement("strong", label));
    cell.append(section);
  }
  if (hasSupplies) cell.classList.add("week-has-supplies");
  if (!hasSupplies || (today && !data.complete)) {
    // An incomplete daily check cannot confirm that an empty future day has no supplies.
    const futureReview = value > data.targetDate && data.state === "NEEDS_REVIEW" && !data.complete;
    const label = today && (data.state !== "READY" || hasSupplies) ? labelFor(data, "result") :
      today || rows.length ? "확정된 안내 없음" :
      futureReview ? "준비물 확인 중" : "등록된 안내 없음";
    cell.append(textElement("small", label, "week-day-status"));
  }
  return cell;
}

function renderRow(title, detail, source, badge, dateValue, needsReview = false) {
  const row = document.createElement("li");
  const heading = document.createElement("div");
  heading.className = "kidsnote-row-heading";
  heading.append(textElement("strong", title));
  if (dateValue || badge) {
    const tag = textElement(dateValue ? "time" : "span", badge, "kidsnote-tag");
    if (dateValue) {
      tag.dateTime = dateValue;
      heading.prepend(tag);
    } else {
      heading.append(tag);
    }
  }
  row.append(heading);
  if (needsReview) row.append(textElement("span", bulletinStatuses.REVIEW_REQUIRED, "kidsnote-review"));
  if (detail) row.append(textElement("p", detail, "kidsnote-row-detail"));
  row.append(textElement("small", source, "kidsnote-source"));
  return row;
}

function start() {
  const button = document.getElementById("supplies-button");
  const dialog = document.getElementById("supplies-dialog");
  if (!button || !dialog) return;
  const details = document.getElementById("supplies-details");
  const status = document.getElementById("supplies-status");
  const dialogDate = document.getElementById("kidsnote-date");
  const dialogState = document.getElementById("kidsnote-state");
  const dialogNote = document.getElementById("kidsnote-status-note");
  const dialogGuidance = document.getElementById("kidsnote-guidance");
  const list = document.getElementById("supplies-list");
  const todayTitle = document.getElementById("kidsnote-today-title");
  const upcomingTitle = document.getElementById("kidsnote-upcoming-title");
  const preparation = document.getElementById("kidsnote-preparation");
  const bulletinGroups = Object.entries(bulletinLists).map(([kind, id]) => [kind, document.getElementById(id)]);
  const login = document.getElementById("supplies-login");
  const dialogLogin = document.getElementById("supplies-dialog-login");
  const endpoint = new URL("./api/supplies/today", location.href);
  const week = document.getElementById("kidsnote-week");
  const weekDays = document.getElementById("week-days");
  const calendarButton = document.getElementById("calendar-button");
  const calendarDialog = document.getElementById("calendar-dialog");
  const calendarMonths = document.getElementById("calendar-months");
  const calendarStatus = document.getElementById("calendar-status");
  const monthTemplate = document.getElementById("calendar-month-template");
  const dateDialog = document.getElementById("calendar-detail");
  const dateTitle = document.getElementById("calendar-detail-title");
  const dateEvents = dateDialog.querySelector(".calendar-events");
  const calendarClose = calendarDialog.querySelector(".dialog-close-btn");
  let renderedCalendar;
  let detailDate;
  const eventsByDate = new Map();
  let current = null;
  let mode = "checking";
  let pending;
  let suspended = false;
  let activeRequest;
  let observedServerTime = 0;
  let observedWeekTime = 0;
  let observedClientTime = 0;
  let displayedMonday;

  function renderWeek(data, dates = data ? schoolWeek(data.targetDate, observedWeekTime) : []) {
    displayedMonday = dates[0];
    week.hidden = !data;
    weekDays.replaceChildren();
    if (!data) return;
    const notices = (data.weekPreparations ?? data.bulletins ?? []).filter(row =>
      row.kind === "PREPARATION" && row.sourceDate <= data.targetDate && dates.includes(row.date));
    const activities = [data.monthlyCalendar, data.nextMonthlyCalendar].flatMap(month => month?.events ?? [])
      .filter(event => event.preparations && includesAgeOne(event));
    weekDays.append(...dates.map(value => weekDayCell(value, data, notices.filter(row => row.date === value), activities)));
  }

  function calendarMonth(month, snapshot, today) {
    const panel = monthTemplate.content.firstElementChild.cloneNode(true);
    const [year, number] = month.split("-");
    const label = year + "년 " + Number(number) + "월";
    const title = panel.querySelector("h3");
    title.id = "calendar-month-" + month;
    title.textContent = label;
    panel.setAttribute("aria-labelledby", title.id);
    const days = panel.querySelector(".calendar-days");
    days.setAttribute("aria-label", label + " 날짜별 행사");
    const message = panel.querySelector(".calendar-month-status");
    const visibleEvents = (snapshot?.events ?? []).filter(includesAgeOne);
    if (!snapshot || snapshot.status === "PENDING") {
      message.textContent = snapshot ? "월간 일정표 갱신 대기" : "월간 일정표 미확인";
      message.hidden = false;
    } else if (!snapshot.events.length) {
      message.textContent = snapshot.status === "AVAILABLE" ? "등록된 행사 없음" : "아직 확인된 행사가 없습니다";
      message.hidden = false;
    } else if (!visibleEvents.length) {
      message.textContent = "확인된 1세 행사가 없습니다";
      message.hidden = false;
    }
    for (const event of visibleEvents) {
      if (!eventsByDate.has(event.date)) eventsByDate.set(event.date, []);
      eventsByDate.get(event.date).push(event);
    }
    const day = new Date(month + "-01T00:00:00Z");
    const monthIndex = day.getUTCMonth();
    while (day.getUTCMonth() === monthIndex) {
      const value = day.toISOString().slice(0, 10);
      const cell = document.createElement("li");
      const dayOfWeek = day.getUTCDay();
      if (day.getUTCDate() === 1) cell.style.gridColumnStart = String(dayOfWeek + 1);
      if (dayOfWeek === 0 || dayOfWeek === 6) cell.classList.add("calendar-weekend");
      const time = textElement("time", String(day.getUTCDate()), "calendar-date");
      time.dateTime = value;
      time.setAttribute("aria-label", fullDate.format(day));
      if (value === today) time.setAttribute("aria-current", "date");
      const events = eventsByDate.get(value);
      if (events) {
        const trigger = document.createElement("button");
        trigger.type = "button";
        trigger.dataset.date = value;
        trigger.setAttribute("aria-haspopup", "dialog");
        trigger.setAttribute("aria-controls", dateDialog.id);
        trigger.setAttribute("aria-label", fullDate.format(day) + " 행사 " + events.length + "개 · " + events[0].title);
        trigger.append(time);
        if (events.length > 1) trigger.append(textElement("small", String(events.length), "calendar-count"));
        trigger.append(textElement("span", events[0].title, "calendar-preview"));
        cell.append(trigger);
      } else {
        cell.append(time);
      }
      days.append(cell);
      day.setUTCDate(day.getUTCDate() + 1);
    }
    return panel;
  }

  function renderDateDetails(value) {
    const events = eventsByDate.get(value);
    dateTitle.textContent = fullDate.format(new Date(value + "T00:00:00Z"));
    dateEvents.setAttribute("aria-label", dateTitle.textContent + " 행사 " + events.length + "개");
    dateEvents.replaceChildren(...events.map(event => {
      const row = document.createElement("li");
      row.className = "calendar-event";
      row.dataset.audience = event.audience;
      if (event.ageOneParticipation) row.dataset.participation = event.ageOneParticipation;
      row.append(textElement("strong", event.title), textElement("span", audienceLabel(event), "calendar-audience"));
      if (event.time) row.append(textElement("time", event.time));
      if (event.preparations) row.append(preparationList(event));
      return row;
    }));
  }

  function clearDateDetails() {
    dateEvents.replaceChildren();
    dateEvents.removeAttribute("aria-label");
    dateTitle.textContent = "";
    detailDate = null;
  }

  function focusCalendarDate(value) {
    (calendarMonths.querySelector(`button[data-date="${value}"]`) ?? calendarClose).focus({ preventScroll: true });
  }

  function renderCalendar(data) {
    const available = data && data.state !== "AUTH_REQUIRED";
    calendarButton.hidden = !data;
    const message = !data ? labelFor(null, mode) : !available ? states.AUTH_REQUIRED :
      mode === "stale" ? "이전 확인 결과" : "";
    calendarStatus.textContent = message;
    calendarStatus.hidden = !message;
    calendarMonths.hidden = !available;
    const key = available ? JSON.stringify([data.targetDate, data.monthlyCalendar]) : null;
    if (key === renderedCalendar) return;
    renderedCalendar = key;
    const focusedDate = document.activeElement?.dataset.date;
    eventsByDate.clear();
    calendarMonths.replaceChildren();
    if (available) {
      calendarMonths.append(calendarMonth(data.targetDate.slice(0, 7), data.monthlyCalendar, data.targetDate));
    }
    if (dateDialog.open) {
      if (eventsByDate.has(detailDate)) {
        renderDateDetails(detailDate);
      } else {
        dateDialog.close();
        clearDateDetails();
        calendarClose.focus({ preventScroll: true });
      }
    } else if (focusedDate && calendarDialog.open) {
      focusCalendarDate(focusedDate);
    }
  }

  function render() {
    const data = current;
    renderWeek(data);
    renderCalendar(data);
    login.hidden = dialogLogin.hidden = mode !== "auth";
    const items = data?.items ?? [];
    const bulletins = (data?.bulletins ?? []).filter((item) =>
      (item.kind !== "INFORMATION" || (item.date !== null && item.date > data.targetDate)) &&
      (item.kind !== "PREPARATION" || item.date >= data.targetDate));
    for (const row of data?.weekPreparations ?? []) {
      if (row.date >= data.targetDate &&
          !bulletins.some(other => other.kind === row.kind &&
          other.date === row.date && other.title === row.title && other.sourceDate === row.sourceDate &&
          other.status === row.status && other.detail === row.detail)) bulletins.push(row);
    }
    const hasItems = items.length > 0;
    const hasNotices = bulletins.length > 0;
    button.classList.toggle("has-items", hasItems || hasNotices);
    list.hidden = todayTitle.hidden = !hasItems;
    if (hasItems || hasNotices) {
      button.setAttribute("aria-description", hasItems ? "오늘 표시할 준비물이 있습니다. 상세 내용을 확인해 주세요." :
        "확인할 일정과 안내가 있습니다.");
    } else {
      button.removeAttribute("aria-description");
    }
    const title = labelFor(data, mode);
    const count = data?.state === "READY" && hasItems ? ` · 전체 ${items.length}개` :
      data?.state === "NEEDS_REVIEW" && items.length ? ` · 확인 ${items.length}개` : "";
    const checkedAt = data?.checkedAt ? new Date(data.checkedAt) : null;
    const checkedDay = checkedAt && kst.format(checkedAt);
    const checked = checkedAt ? [
      checkedDay !== data.targetDate && checkedDay.slice(5).replace("-", "/"),
      clock.format(checkedAt) + " 확인",
    ].filter(Boolean).join(" ") : "";
    const failure = mode === "stale" || (ready(data?.state) && data?.latestAttempt?.status === "FAILED");
    const note = [checked, failure && "이전 확인 결과",
      data?.state === "AUTH_REQUIRED" && "보호자가 키즈노트 인증을 확인해 주세요"].filter(Boolean).join(" · ");
    const guidance = data?.state === "NEEDS_REVIEW" && !hasItems && !data.guardianConfirmation ?
        "오늘 준비물 확인이 아직 끝나지 않았어요." : "";
    const isTomorrowPreview = Boolean(data && data.targetDate > kst.format(new Date(data.serverNow)));
    const statusHead = (isTomorrowPreview ? "내일 미리보기 · " : "") + title + count;
    status.textContent = [statusHead, note].filter(Boolean).join(" · ");
    dialogState.textContent = data?.state === "READY" && hasItems
      ? `${isTomorrowPreview ? "내일" : "오늘"} 준비물 ${items.length}개`
      : statusHead;
    dialogNote.hidden = !note;
    dialogNote.textContent = note;
    dialogGuidance.hidden = !guidance;
    dialogGuidance.textContent = guidance;
    dialogDate.hidden = !data;
    if (data) {
      dialogDate.dateTime = data.targetDate;
      dialogDate.textContent = (isTomorrowPreview ? "내일 미리보기 · " : "") + fullDate.format(new Date(data.targetDate + "T00:00:00Z"));
    } else {
      dialogDate.removeAttribute("datetime");
      dialogDate.textContent = "";
    }
    list.replaceChildren(...items.map((item) => renderRow(item.label, item.condition,
      `${sources[item.sourceType]} · ${item.sourceDate}`, item.quantity)));
    for (const [kind, groupList] of bulletinGroups) {
      const rows = bulletins.filter((item) => item.kind === kind);
      rows.sort((a, b) => (a.date ?? "\uffff").localeCompare(b.date ?? "\uffff"));
      if (kind === "PREPARATION") {
        groupList.hidden = upcomingTitle.hidden = rows.length === 0;
        preparation.hidden = !hasItems && rows.length === 0;
      } else {
        groupList.parentElement.hidden = rows.length === 0;
      }
      groupList.replaceChildren(...rows.map((item) => renderRow(item.title, item.detail,
        `${item.status === "VERIFIED" ? `${bulletinStatuses.VERIFIED} · ` : ""}게시 ${item.sourceDate}`,
        item.date ? dayLabel(item.date) : kind === "INFORMATION" ? "" : "날짜 미확인",
        item.date, item.status === "REVIEW_REQUIRED")));
    }
  }

  function update(next, nextMode) {
    current = next;
    mode = nextMode;
    render();
  }

  function nextRefreshDelay() {
    const nowMs = observedServerTime ? observedServerTime + Math.max(0, Date.now() - observedClientTime) : Date.now();
    const kstNow = new Date(nowMs + 9 * 3600_000);
    const hm = kstNow.getUTCHours() * 60 + kstNow.getUTCMinutes();
    const inUpdateWindow = (hm >= 20 * 60 + 20 && hm <= 21 * 60 + 10) || (hm >= 5 * 60 + 50 && hm <= 6 * 60 + 15);
    if (mode !== "result" || !ready(current?.state) || inUpdateWindow) return 2 * 60 * 1000;
    return 15 * 60 * 1000;
  }

  function expireDate() {
    if (!current) return;
    const elapsed = Date.now() - observedClientTime;
    const serverTime = observedServerTime + elapsed;
    if (elapsed < 0 || !isValidTargetDateForServerTime(current.targetDate, serverTime) ||
        (current.targetDate < expectedBoardDate(serverTime))) {
      update(null, "connect");
      refresh();
      return;
    }
    const dates = schoolWeek(current.targetDate, observedWeekTime + elapsed);
    if (dates[0] !== displayedMonday) renderWeek(current, dates);
  }

  function onConnectionFailure() {
    expireDate();
    if (mode === "auth") return;
    if (ready(current?.state)) update(current, "stale");
    else update(null, "connect");
  }

  async function refresh() {
    if (activeRequest || suspended) return;
    clearTimeout(pending);
    const request = new AbortController();
    activeRequest = request;
    const startedAt = Date.now();
    const timeout = setTimeout(() => {
      if (activeRequest !== request) return;
      request.abort();
      onConnectionFailure();
      activeRequest = null;
      if (!suspended) pending = setTimeout(refresh, nextRefreshDelay());
    }, 8000);
    let receivedResponse = false;
    try {
      const response = await fetch(endpoint, {
        cache: "no-store", credentials: "same-origin", redirect: "manual", signal: request.signal,
        headers: { Accept: "application/json" },
      });
      if (suspended || activeRequest !== request) return;
      receivedResponse = true;
      if ([401, 403].includes(response.status) || response.type === "opaqueredirect" || response.redirected) {
        update(null, "auth");
      } else if (response.status >= 500) {
        onConnectionFailure();
      } else if (!response.ok || !/^application\/json\b/i.test(response.headers.get("content-type") ?? "")) {
        update(null, "connect");
      } else {
        const data = await response.json();
        if (suspended || activeRequest !== request) return;
        if (!validateSupplies(data)) return update(null, "connect");
        // A stale replica must not undo a newer correction or cancellation.
        if (current && (Date.parse(data.evaluatedAt) < Date.parse(current.evaluatedAt) ||
            (data.publishedAt && current.publishedAt && Date.parse(data.publishedAt) < Date.parse(current.publishedAt)))) {
          return onConnectionFailure();
        }
        const receivedAt = Date.now();
        const duration = receivedAt - startedAt;
        // Upper bound the server time to avoid accepting a result in flight across midnight.
        const elapsed = Math.max(0, receivedAt - observedClientTime);
        const previousEstimate = observedServerTime ? observedServerTime + elapsed : 0;
        const serverTime = Math.max(Date.parse(data.serverNow) + duration, previousEstimate);
        if (duration < 0 || !isValidTargetDateForServerTime(data.targetDate, serverTime)) return update(null, "connect");
        // Crossing 20:00 uses a lower bound so a slow request cannot advance the week early.
        observedWeekTime = Math.max(Date.parse(data.serverNow), observedWeekTime ? observedWeekTime + elapsed : 0);
        observedServerTime = serverTime;
        observedClientTime = receivedAt;
        if (data.state === "AUTH_REQUIRED" || !validateMonthlyCalendar(data.monthlyCalendar, data.targetDate)) delete data.monthlyCalendar;
        if (data.state === "AUTH_REQUIRED" || !validateMonthlyCalendar(data.nextMonthlyCalendar, data.targetDate, 1)) delete data.nextMonthlyCalendar;
        if (data.state === "AUTH_REQUIRED") {
          delete data.bulletins;
          delete data.weekPreparations;
        }
        update(familySupplies(data), "result");
      }
    } catch {
      if (!suspended && activeRequest === request) {
        if (receivedResponse) update(null, "connect");
        else onConnectionFailure();
      }
    } finally {
      clearTimeout(timeout);
      if (activeRequest === request) {
        activeRequest = null;
        if (!suspended) pending = setTimeout(refresh, nextRefreshDelay());
      }
    }
  }

  button.hidden = details.hidden = false;
  button.addEventListener("click", () => {
    expireDate();
    if (!observedClientTime || Date.now() - observedClientTime > 15000) refresh();
    dialog.showModal();
  });
  calendarButton.addEventListener("click", () => {
    expireDate();
    if (current && dialog.open) {
      renderCalendar(current);
      calendarDialog.showModal();
    }
  });
  calendarMonths.addEventListener("click", event => {
    const value = event.target.closest("button[data-date]")?.dataset.date;
    if (!value) return;
    expireDate();
    if (!calendarDialog.open || !eventsByDate.has(value)) return;
    detailDate = value;
    renderDateDetails(value);
    dateDialog.showModal();
    dateDialog.querySelector(".dialog-body").scrollTop = 0;
  });
  dateDialog.addEventListener("close", () => {
    if (dateDialog.open) return;
    if (calendarDialog.open && detailDate && !calendarMonths.contains(document.activeElement)) focusCalendarDate(detailDate);
    clearDateDetails();
  });
  calendarDialog.addEventListener("close", () => {
    if (dialog.open && !calendarDialog.open) {
      (calendarButton.hidden ? dialog.querySelector(".dialog-close-btn") : calendarButton).focus({ preventScroll: true });
    }
  });
  render();
  function suspend() {
    suspended = true;
    clearTimeout(pending);
    activeRequest?.abort();
    activeRequest = null;
    update(null, "checking");
  }
  function resume() {
    suspended = false;
    refresh();
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) suspend();
    else resume();
  });
  window.addEventListener("online", refresh);
  window.addEventListener("pagehide", suspend);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) resume();
  });
  setInterval(expireDate, 1000);
  refresh();
}

export function createSuppliesController({
  endpoint = "./api/supplies/today",
  fetchImpl = globalThis.fetch?.bind(globalThis),
  now = Date.now,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
  onUpdate = () => {},
} = {}) {
  let current = null;
  let mode = "checking";
  let pending;
  let suspended = false;
  let activeRequest;
  let observedServerTime = 0;
  let observedWeekTime = 0;
  let observedClientTime = 0;

  function update(next, nextMode) {
    current = next;
    mode = nextMode;
    onUpdate({ data: current, mode, observedServerTime, observedWeekTime, observedClientTime });
  }

  function nextRefreshDelay() {
    const nowMs = observedServerTime ? observedServerTime + Math.max(0, now() - observedClientTime) : now();
    const kstNow = new Date(nowMs + 9 * 3600_000);
    const hm = kstNow.getUTCHours() * 60 + kstNow.getUTCMinutes();
    const inUpdateWindow = (hm >= 20 * 60 + 20 && hm <= 21 * 60 + 10) || (hm >= 5 * 60 + 50 && hm <= 6 * 60 + 15);
    if (mode !== "result" || !ready(current?.state) || inUpdateWindow) return 2 * 60 * 1000;
    return 15 * 60 * 1000;
  }

  function onConnectionFailure() {
    if (mode === "auth") return;
    if (ready(current?.state)) update(current, "stale");
    else update(null, "connect");
  }

  async function refresh() {
    if (activeRequest || suspended) return;
    clearTimer(pending);
    const request = new AbortController();
    activeRequest = request;
    const startedAt = now();
    const timeout = setTimer(() => {
      if (activeRequest !== request) return;
      request.abort();
      onConnectionFailure();
      activeRequest = null;
      if (!suspended) pending = setTimer(refresh, nextRefreshDelay());
    }, 8000);
    let receivedResponse = false;
    try {
      const response = await fetchImpl(endpoint, {
        cache: "no-store", credentials: "same-origin", redirect: "manual", signal: request.signal,
        headers: { Accept: "application/json" },
      });
      if (suspended || activeRequest !== request) return;
      receivedResponse = true;
      if ([401, 403].includes(response.status) || response.type === "opaqueredirect" || response.redirected) {
        update(null, "auth");
      } else if (response.status >= 500) {
        onConnectionFailure();
      } else if (!response.ok || !/^application\/json\b/i.test(response.headers.get("content-type") ?? "")) {
        update(null, "connect");
      } else {
        const data = await response.json();
        if (suspended || activeRequest !== request) return;
        if (!validateSupplies(data)) return update(null, "connect");
        if (current && (Date.parse(data.evaluatedAt) < Date.parse(current.evaluatedAt) ||
            (data.publishedAt && current.publishedAt && Date.parse(data.publishedAt) < Date.parse(current.publishedAt)))) {
          return onConnectionFailure();
        }
        const receivedAt = now();
        const duration = receivedAt - startedAt;
        const elapsed = Math.max(0, receivedAt - observedClientTime);
        const previousEstimate = observedServerTime ? observedServerTime + elapsed : 0;
        const serverTime = Math.max(Date.parse(data.serverNow) + duration, previousEstimate);
        if (duration < 0 || !isValidTargetDateForServerTime(data.targetDate, serverTime)) return update(null, "connect");
        observedWeekTime = Math.max(Date.parse(data.serverNow), observedWeekTime ? observedWeekTime + elapsed : 0);
        observedServerTime = serverTime;
        observedClientTime = receivedAt;
        if (data.state === "AUTH_REQUIRED" || !validateMonthlyCalendar(data.monthlyCalendar, data.targetDate)) delete data.monthlyCalendar;
        if (data.state === "AUTH_REQUIRED" || !validateMonthlyCalendar(data.nextMonthlyCalendar, data.targetDate, 1)) delete data.nextMonthlyCalendar;
        if (data.state === "AUTH_REQUIRED") {
          delete data.bulletins;
          delete data.weekPreparations;
        }
        update(familySupplies(data), "result");
      }
    } catch {
      if (!suspended && activeRequest === request) {
        if (receivedResponse) update(null, "connect");
        else onConnectionFailure();
      }
    } finally {
      clearTimer(timeout);
      if (activeRequest === request) {
        activeRequest = null;
        if (!suspended) pending = setTimer(refresh, nextRefreshDelay());
      }
    }
  }

  function suspend() {
    suspended = true;
    clearTimer(pending);
    activeRequest?.abort();
    activeRequest = null;
    update(null, "checking");
  }

  function resume() {
    suspended = false;
    refresh();
  }

  return {
    refresh, suspend, resume, nextRefreshDelay,
    getSnapshot: () => ({ current, mode, observedServerTime, observedWeekTime, observedClientTime }),
  };
}

if (typeof document !== "undefined" && document.documentElement.dataset.suppliesEnabled === "true") start();
