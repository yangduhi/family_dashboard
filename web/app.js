import { DAYCARE_SVG, FIXED_LOCATION, STEP_ILLUSTRATIONS, STEP_META, THEMES } from "./assets.js?release=v43";
import { createStampAudio } from "./stamp-audio.js?release=v43";
import { getRoutine } from "./routines.js?release=v43";
import { getRoutineSettings, getRunView, migrateLegacyV1, seoulDateKey, storedImageUrl, validateStateV2 } from "./routine_state.js?release=v43";
import { bootstrapDashboard, commitCommand, readState, readMirrorMeta, writeMirrorMeta, restoreInitialState, subscribeToState } from "./routine_store.js?release=v43";
import { loadRoutineMedia, selectRoutineMedia } from "./routine_media.js?release=v43";
import { createRoutineSettings } from "./routine_settings.js?release=v43";
import { createLocalStateSync } from "./local_state_sync.js?release=v43";
import * as afterSchool from "./after_school_view.js?release=v43";
import { createAfterSchoolPlay } from "./after_school_play.js?release=v43";
import * as routineWeather from "./routine_weather.js?release=v43";

export const UNDO_HOLD_MS = 1500;
export const PARENT_HOLD_MS = 3000;

const STAMP_SETTLE_MS = 320;
const WEATHER_CACHE_KEY = "family_dashboard_weather_cache_v2";
const AIR_FORECAST_CACHE_KEY = "family_dashboard_air_forecast_v1";
const SEOUL_WEATHER_DATE = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul", dateStyle: "short" });
const SEOUL_WEATHER_HOUR = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Seoul", hour: "2-digit", hourCycle: "h23" });
const SEOUL_FETCH_TIME = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const COMMUTE_HOURS = [9, 16];
const WEATHER_CACHE_MAX_MS = routineWeather.FORECAST_MAX_AGE_MS;
const CURRENT_MAX_MS = 60 * 60 * 1000;
const SEOUL_LONG_DATE = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", year: "numeric",
  month: "long", day: "numeric", weekday: "long" });
const SEOUL_SHORT_DATE = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "numeric",
  day: "numeric", weekday: "short" });
const DEFAULT_CHILD_NAME = "친구야";

export function resolveThemeMascotUrl(state, themeId = state?.theme) {
  const custom = state?.customImages || {};
  return custom[`mascot_${themeId}`] || custom.mascot || null;
}

export function resolveThemeStampUrl(state, themeId = state?.theme) {
  const custom = state?.customImages || {};
  const themeStamp = custom[`stamp_${themeId}`];
  if (THEMES[themeId]?.preferThemeMedia && custom[`mascot_${themeId}`]) return themeStamp || null;
  return themeStamp || custom.stamp || null;
}

function asString(value) {
  if (typeof value === "string") return value;
  if (value == null || typeof value === "symbol") return "";
  try { return String(value); } catch { return ""; }
}

function parseMinutesOfDay(hhmm) {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(asString(hhmm));
  if (!match) return 8 * 60 + 50;
  return Number(match[1]) * 60 + Number(match[2]);
}

export function computeCountdown(nowDate, prepStartTime, departureTime) {
  const nowMin = nowDate.getHours() * 60 + nowDate.getMinutes();
  const startMin = parseMinutesOfDay(prepStartTime);
  const depMin = parseMinutesOfDay(departureTime);
  const remainingMinutes = Math.max(0, depMin - nowMin);
  const isPastDeparture = nowMin >= depMin;

  let timeProgressPct = 100;
  if (!isPastDeparture) {
    const span = Math.max(10, depMin - startMin);
    const elapsed = Math.max(0, nowMin - startMin);
    timeProgressPct = Math.min(100, Math.max(0, Math.round((elapsed / span) * 100)));
  }

  let formattedRemaining = `${remainingMinutes}분 남았어요`;
  if (isPastDeparture) {
    formattedRemaining = "출발 시간이에요! (0분)";
  } else if (remainingMinutes >= 60) {
    const h = Math.floor(remainingMinutes / 60);
    const m = remainingMinutes % 60;
    formattedRemaining = m === 0 ? `${h}시간 남았어요` : `${h}시간 ${m}분 남았어요`;
  }

  return {
    remainingMinutes,
    timeProgressPct,
    isPastDeparture,
    formattedRemaining,
  };
}

function timely(timestamp, now, maxAge) {
  return Number.isFinite(timestamp) && timestamp <= now && now - timestamp <= maxAge;
}

function airQualityDisplay(pm25, pm10) {
  if (![pm25, pm10].every(value => Number.isFinite(value) && value >= 0)) return { grade: "확인 불가", cls: "" };
  const v25 = pm25;
  const v10 = pm10;
  if (v25 <= 15 && v10 <= 30) return { grade: "좋음", cls: "good" };
  if (v25 <= 35 && v10 <= 80) return { grade: "보통", cls: "moderate" };
  if (v25 <= 75 && v10 <= 150) return { grade: "나쁨", cls: "bad" };
  return { grade: "매우나쁨", cls: "very-bad" };
}

function formatKoreanTimeLabel(hhmm) {
  const [hStr, mStr] = (asString(hhmm) || "08:50").split(":");
  const h = Number(hStr);
  const period = h < 12 ? "오전" : "오후";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${period} ${h12}:${mStr}`;
}

/* ---------- Browser App Controller ---------- */
function isAnimatedImage(url, mimeType) {
  return /^image\/(?:gif|webp)$/i.test(mimeType || "") || /^data:image\/(?:gif|webp)[;,]/i.test(url || "");
}

async function createActionPoster(url, blob) {
  let image;
  try {
    if (blob && typeof createImageBitmap === "function") {
      image = await createImageBitmap(blob);
    } else {
      image = new Image();
      image.src = url;
      await image.decode();
    }
    const width = image.naturalWidth ?? image.width;
    const height = image.naturalHeight ?? image.height;
    const scale = Math.min(1, 512 / Math.max(width, height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png");
  } catch {
    return null;
  } finally {
    image?.close?.();
  }
}

function setMediaSlot(container, customUrl, fallbackSvg, altText, fallbackUrl = null) {
  container.replaceChildren();
  if (customUrl) {
    const img = document.createElement("img");
    img.src = customUrl;
    img.alt = altText;
    img.addEventListener(
      "error",
      () => {
        if (img.parentNode === container) setMediaSlot(container, fallbackUrl, fallbackSvg, altText);
      },
      { once: true }
    );
    container.appendChild(img);
    return;
  }
  const tpl = document.createElement("template");
  tpl.innerHTML = fallbackSvg.trim();
  container.appendChild(tpl.content);
}

function setStampSlot(container, customStampUrl, themeMascotUrl, theme) {
  if (customStampUrl) {
    setMediaSlot(container, customStampUrl, theme.stampSvg, theme.stampTitle);
    return;
  }
  if (themeMascotUrl) {
    container.replaceChildren();
    const seal = document.createElement("div");
    seal.className = "stamp-generated";
    const img = document.createElement("img");
    img.src = themeMascotUrl;
    img.alt = theme.stampTitle;
    img.addEventListener(
      "error",
      () => {
        const tpl = document.createElement("template");
        tpl.innerHTML = theme.stampSvg.trim();
        container.replaceChildren(tpl.content);
      },
      { once: true }
    );
    const banner = document.createElement("span");
    banner.className = "stamp-generated-banner";
    banner.textContent = theme.stampTitle;
    seal.append(img, banner);
    container.appendChild(seal);
    return;
  }
  setMediaSlot(container, null, theme.stampSvg, theme.stampTitle);
}


function setupClockExpansion(face) {
  const home = document.getElementById("clock-home");
  const trigger = document.getElementById("clock-expand");
  const dialog = document.getElementById("clock-dialog");
  const close = document.getElementById("clock-close");
  const root = document.documentElement;
  let pointer = null;
  let hold = 0;
  let requestedFullscreen = false;
  let historyClosing = false;

  function cancelHold() {
    clearTimeout(hold);
    const captured = pointer;
    pointer = null;
    trigger.classList.remove("is-holding");
    if (captured !== null && trigger.hasPointerCapture(captured)) trigger.releasePointerCapture(captured);
  }

  function openClock() {
    cancelHold();
    if (dialog.open || historyClosing || document.querySelector("dialog[open]")) return;
    dialog.append(face);
    dialog.showModal();
    close.focus({ preventScroll: true });
    if (!history.state?.expandedClock) {
      history.pushState({ ...history.state, expandedClock: true }, "");
    }
    // An installed PWA or the parent's fullscreen board already fills the screen.
    if (!document.fullscreenElement && !matchMedia("(display-mode: fullscreen)").matches && root.requestFullscreen) {
      requestedFullscreen = true;
      root.requestFullscreen().then(() => {
        if (!dialog.open && document.fullscreenElement === root) document.exitFullscreen().catch(() => {});
      }).catch(() => { requestedFullscreen = false; });
    }
  }

  function closeClock() {
    if (dialog.open) dialog.close();
  }

  function insideCircle(event) {
    const rect = trigger.getBoundingClientRect();
    return Math.hypot(event.clientX - rect.left - rect.width / 2,
      event.clientY - rect.top - rect.height / 2) <= rect.width / 2;
  }
  window.addEventListener("pointerdown", (event) => {
    if (pointer !== null && event.pointerId !== pointer) cancelHold();
  }, true);
  trigger.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || event.button !== 0 || !insideCircle(event)) return;
    event.preventDefault();
    pointer = event.pointerId;
    trigger.setPointerCapture(pointer);
    trigger.classList.add("is-holding");
    hold = setTimeout(openClock, 650);
  });
  trigger.addEventListener("pointermove", (event) => {
    if (event.pointerId === pointer && !insideCircle(event)) cancelHold();
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    trigger.addEventListener(type, (event) => { if (event.pointerId === pointer) cancelHold(); });
  }
  window.addEventListener("blur", cancelHold);
  window.addEventListener("resize", cancelHold);
  window.addEventListener("pagehide", cancelHold);
  document.addEventListener("visibilitychange", () => { if (document.hidden) cancelHold(); });
  trigger.addEventListener("contextmenu", (event) => event.preventDefault());
  trigger.addEventListener("click", (event) => { if (event.detail === 0) openClock(); });
  close.addEventListener("click", closeClock);
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); closeClock(); });
  window.addEventListener("popstate", () => {
    historyClosing = false;
    if (!history.state?.expandedClock) closeClock();
    else openClock();
  });
  document.addEventListener("fullscreenchange", () => {
    if (requestedFullscreen && !document.fullscreenElement) closeClock();
  });
  dialog.addEventListener("close", () => {
    home.insertBefore(face, trigger);
    if (requestedFullscreen && document.fullscreenElement === root) document.exitFullscreen().catch(() => {});
    requestedFullscreen = false;
    trigger.focus({ preventScroll: true });
    if (history.state?.expandedClock) {
      historyClosing = true;
      history.back();
    }
  });
}


function setupShellUpdates({ html, parentDialog }) {
  const release = document.querySelector('meta[name="family-dashboard-release"]')?.content;
  const boardName = html.dataset.suppliesEnabled === "true" ? "가족 보드" : "공개 보드";
  const status = document.getElementById("shell-status");
  const checkButton = document.getElementById("shell-check");
  const updateButton = document.getElementById("shell-update");
  document.getElementById("shell-release").textContent = release ? `${boardName} · ${release}` : boardName;

  function show(text, state = "unknown") {
    status.textContent = text;
    status.dataset.state = state;
    checkButton.disabled = state === "checking";
  }

  if (!release || !("serviceWorker" in navigator) || !location.protocol.startsWith("http")) {
    show("확인 불가");
    checkButton.hidden = true;
    return () => {};
  }
  const worker = navigator.serviceWorker;
  let registration;
  let pending;
  let hadController = Boolean(worker.controller);

  function installedVersion(controller) {
    return new Promise((resolve) => {
      if (!controller) return resolve(null);
      const channel = new MessageChannel();
      const timer = setTimeout(() => finish(null), 2000);
      function finish(value) {
        clearTimeout(timer);
        channel.port1.close();
        resolve(typeof value === "string" && /^[a-z0-9-]{1,40}$/.test(value) ? value : null);
      }
      channel.port1.onmessage = ({ data }) => finish(data);
      controller.postMessage("family-dashboard-release", [channel.port2]);
    });
  }

  // Root navigation may return the installed HTML even with no-store. The worker
  // script itself is outside the app cache on both deployment paths.
  async function deployedVersion(signal) {
    const response = await fetch("./sw.js", { cache: "no-store", redirect: "error", signal });
    if (response.status !== 200 || !/^(text|application)\/javascript\b/i.test(response.headers.get("content-type"))) return null;
    return (await response.text()).match(/^const CACHE_VERSION = "([a-z0-9-]{1,40})";\r?$/m)?.[1];
  }

  async function checkVersion() {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    const controller = worker.controller;
    const visible = parentDialog.open;
    const timer = setTimeout(() => request.abort(), 6000);
    if (visible) show(navigator.onLine ? "확인 중…" : "오프라인 · 확인 불가", navigator.onLine ? "checking" : "unknown");
    try {
      const [installed, deployed] = await Promise.all([
        installedVersion(controller),
        visible && navigator.onLine ? deployedVersion(request.signal).catch(() => null) : null,
      ]);
      if (pending !== request || controller !== worker.controller) return;
      if (installed) updateButton.hidden = installed === release;
      if (!visible || !parentDialog.open) return;
      if (!navigator.onLine) return show("오프라인 · 확인 불가");
      if (!deployed || !installed || request.signal.aborted) return show("확인 불가");
      if (deployed !== release) {
        show(installed === deployed ? "새 버전 준비 완료" : "업데이트 필요", "update");
      } else if (installed === release && !registration?.installing && !registration?.waiting) {
        show("최신 버전", "current");
      } else {
        show("확인 불가");
      }
    } catch {
      if (pending === request && visible) show("확인 불가");
    } finally {
      clearTimeout(timer);
      if (pending === request) pending = null;
    }
  }

  function update() {
    if (document.hidden) return;
    void checkVersion();
    if (registration) {
      if (registration.waiting) registration.waiting.postMessage("family-dashboard-skip-waiting");
      registration.update().catch(() => {});
    } else worker.register("./sw.js", { scope: "./", updateViaCache: "none" }).then((result) => {
      registration = result;
      if (registration.waiting) registration.waiting.postMessage("family-dashboard-skip-waiting");
      registration.addEventListener("updatefound", () => {
        const installing = registration.installing;
        installing?.addEventListener("statechange", () => {
          if (installing.state === "redundant") void checkVersion();
        });
      });
      if (worker.controller) void checkVersion();
    }).catch(() => {});
  }

  worker.addEventListener("controllerchange", () => {
    const upgraded = hadController;
    hadController = Boolean(worker.controller);
    if (upgraded && !document.querySelector("dialog[open]")) {
      location.replace(new URL("./", location.href));
      return;
    }
    void checkVersion();
  });
  checkButton.addEventListener("click", update);
  updateButton.addEventListener("click", async () => {
    updateButton.disabled = true;
    updateButton.textContent = "적용 중…";
    try {
      if (registration?.waiting) registration.waiting.postMessage("family-dashboard-skip-waiting");
      await registration?.update().catch(() => {});
      const installed = await installedVersion(worker.controller).catch(() => null);
      if (!installed || installed === release) {
        const keys = await caches.keys().catch(() => []);
        await Promise.all(keys.filter((k) => k.startsWith("family-dashboard:")).map((k) => caches.delete(k)));
        if (registration) await registration.unregister().catch(() => {});
      }
    } finally {
      location.replace(new URL("./", location.href));
    }
  });
  document.addEventListener("visibilitychange", update);
  window.addEventListener("pageshow", update);
  window.addEventListener("online", update);
  window.addEventListener("offline", checkVersion);
  setInterval(update, 30 * 60 * 1000);
  update();
  return update;
}

async function initDashboardApp(ports = {}) {
  const now = ports.now ? ports.now() : new Date();
  const dateKey = seoulDateKey(now);
  const defaults = { childName: DEFAULT_CHILD_NAME };
  let bootError;
  let initial;
  try {
    initial = await bootstrapDashboard(now, { legacyDefaults: defaults });
  } catch (error) {
    bootError = error;
    initial = { document: migrateLegacyV1(null, null, null, dateKey, defaults),
      context: { dateKey, routineId: "morning" }, recovery: [] };
  }
  let board = initial.document;
  let context = initial.context;
  let routine, run, view, state, feedback;
  const systemMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const stampAudio = (ports.createStampAudio ?? createStampAudio)();
  const afterSchoolPlay = createAfterSchoolPlay(document.querySelector("#after-school-play"), {
    attachHoldBehavior,
    playSound: (action, value) => { if (state.soundEnabled) void stampAudio.learning(action, value); },
    prepareWords: stampAudio.prepareWords,
  });
  let stampInputReadyAt = 0;
  let childWritePending = false;
  let previousProgress = "";
  let wakeLockSentinel = null;
  let activeStepMedia = { key: "", byStep: {} };
  let mediaTicket = 0;
  let mediaKey = "";
  const actionPosters = new Map();
  let pendingRevokeUrls = [];
  let weatherData = loadCachedWeather(WEATHER_CACHE_KEY);
  let tomorrowAir = loadCachedWeather(AIR_FORECAST_CACHE_KEY);
  let airData = null;
  let weatherPending;
  let weatherDay;
  let weatherTimeState;
  let clockMinute;
  let editor;
  let mirror;
  let inputEpoch = 0;
  let cancelHold;
  let boardError = "";
  let errorStepId = null;

  function readRun() {
    routine = getRoutine(context.routineId);
    run = board.days[context.dateKey][context.routineId];
    view = getRunView(board, context);
    const settings = getRoutineSettings(board, context.routineId);
    for (const [slot, value] of Object.entries(settings.customImages)) {
      settings.customImages[slot] = storedImageUrl(value);
    }
    state = { ...settings, schoolLabel: board.preferences.schoolLabel,
      prepStartTime: board.preferences.prepStartTime, departureTime: board.preferences.departureTime };
    feedback = settings.feedback;
  }
  readRun();

  const els = {
    html: document.documentElement,
    headerMascot: document.getElementById("header-mascot"),
    datePill: document.getElementById("date-pill"),
    clockFace: document.getElementById("clock-face"),
    weatherZone: document.querySelector(".weather-zone"),
    airBadge: document.getElementById("air-badge"),
    airGrade: document.getElementById("air-grade"),
    airPM25: document.getElementById("air-pm25"),
    weatherEmoji: document.getElementById("weather-emoji"),
    weatherTemp: document.getElementById("weather-temp"),
    weatherCond: document.getElementById("weather-cond"),
    weatherSource: document.getElementById("weather-source"),
    weatherRange: document.getElementById("weather-range"),
    tomorrowDate: document.getElementById("tomorrow-date"),
    tomorrowIcon: document.getElementById("tomorrow-icon"),
    tomorrowLow: document.getElementById("tomorrow-low"),
    tomorrowHigh: document.getElementById("tomorrow-high"),
    tomorrowCondition: document.getElementById("tomorrow-condition"),
    tomorrowRange: document.getElementById("tomorrow-range"),
    hourlyStrip: document.getElementById("hourly-strip"),
    commuteForecasts: [...document.querySelectorAll(".commute-forecast")].map(card => ({
      feelsLike: card.querySelector("[data-feels]"),
      rain: card.querySelector("[data-rain]"),
    })),
    countdownLabel: document.getElementById("countdown-label"),
    countdownValue: document.getElementById("countdown-value"),
    cheerBubble: document.getElementById("cheer-bubble"),
    progressCountPill: document.getElementById("progress-count-pill"),
    progressFill: document.getElementById("progress-fill"),
    trackMascot: document.getElementById("track-mascot"),
    daycareIcon: document.getElementById("daycare-icon"),
    departureBadge: document.getElementById("departure-badge"),
    cardsGrid: document.getElementById("cards-grid"),
    parentLockBtn: document.getElementById("parent-lock-btn"),
    parentHoldRing: document.getElementById("parent-hold-ring"),
    parentDialog: document.getElementById("parent-dialog"),
    btnFullscreen: document.getElementById("btn-fullscreen"),
    saveStatusNote: document.getElementById("save-status-note"),
  };

  function revokeUrls(urls) {
    urls.forEach((url) => {
      if (url && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
        try {
          URL.revokeObjectURL(url);
        } catch {
          // Ignore revoke error
        }
      }
    });
  }

  function revokePendingUrls() {
    if (pendingRevokeUrls.length === 0) return;
    const toRevoke = pendingRevokeUrls;
    pendingRevokeUrls = [];
    revokeUrls(toRevoke);
  }

  const identity = () => [context.dateKey, context.routineId, state.theme].join("/");
  const sameContext = (left, right) => left.dateKey === right.dateKey && left.routineId === right.routineId;

  function invalidateInput() {
    inputEpoch++;
    cancelHold?.();
    cancelHold = null;
  }

  function showFailure(error, stepId) {
    if (error?.code === "INVALID_STORED_STATE") {
      boardError = "저장된 기록을 확인해야 해요. 부모 설정에서 확인해 주세요.";
    } else if (error?.code === "REVISION_CONFLICT") {
      boardError = "진행을 새로 불러왔어요. 다시 눌러 주세요.";
    } else {
      boardError = "저장하지 못했어요. 한 번 더 눌러 주세요.";
    }
    errorStepId = stepId || view.activeStepId || view.lastDoneStepId;
    if (els.saveStatusNote) els.saveStatusNote.textContent = boardError;
    const target = els.cardsGrid.querySelector('[data-step-id="' + errorStepId + '"]');
    if (target) {
      let note = target.querySelector(".routine-save-error");
      if (!note) {
        note = document.createElement("p");
        note.className = "routine-save-error";
        note.setAttribute("role", "alert");
        target.appendChild(note);
      }
      note.textContent = boardError;
    }
  }

  function adoptDocument(doc, next = context) {
    if (doc.revision < board.revision) return;
    const changedContext = !sameContext(context, next);
    if (changedContext || doc.revision !== board.revision) invalidateInput();
    if (changedContext) {
      stampAudio.stop();
      stampInputReadyAt = 0;
    }
    board = doc;
    context = next;
    const wasAudible = state.soundEnabled;
    const hadJingle = feedback.finalJingle;
    readRun();
    if (wasAudible && !state.soundEnabled || hadJingle && !feedback.finalJingle) stampAudio.stop();
    applyFeedbackMotion();
    renderAll();
  }

  async function commit(command) {
    try {
      if (bootError) throw bootError;
      const result = await commitCommand(command);
      boardError = "";
      errorStepId = null;
      if (["selectRoutine", "resetRoutine", "undo", "setCoatSkipped"].includes(command.type)) stampAudio.stop();
      adoptDocument(result.document, command.type === "selectRoutine" ? command.context : context);
      void mirror?.mirrorLatest(result.document);
      return result;
    } catch (error) {
      if (error?.code === "REVISION_CONFLICT") {
        const latest = await readState();
        if (latest) adoptDocument(latest);
      }
      showFailure(error, command.payload?.stepId || command.payload?.expectedStepId);
      throw error;
    }
  }

  async function updateMedia({ reroll = false } = {}) {
    const key = identity();
    const scope = { routineId: context.routineId, themeId: state.theme };
    const ticket = ++mediaTicket;
    mediaKey = key;
    const pool = await loadRoutineMedia(scope);
    if (ticket !== mediaTicket || key !== identity()) return;
    const previous = run.mediaSelectionByTheme[scope.themeId] || {};
    let selectionCommitted = false;
    const displayed = activeStepMedia.key === key ? Object.fromEntries(
      Object.entries(activeStepMedia.byStep).map(([id, record]) => [id, record.id]),
    ) : {};
    const exclusions = scope.routineId === "morning" ? displayed : (reroll ? previous : {});
    const choices = selectRoutineMedia({ ...scope, pool, previous: exclusions });
    for (const { id } of routine.steps) {
      if (scope.routineId === "after_school" && !reroll && pool[id]?.some((item) => item.id === previous[id])) {
        choices[id] = previous[id];
      }
    }
    if (scope.routineId === "after_school" && routine.steps.some(({ id }) => (previous[id] ?? null) !== choices[id])) {
      const command = { context: { ...context }, expectedRevision: board.revision, type: "setMediaSelection",
        payload: { themeId: scope.themeId, selection: choices } };
      try {
        const result = await commitCommand(command);
        if (ticket !== mediaTicket || key !== identity()) return;
        if (result.document.revision >= board.revision) {
          board = result.document;
          readRun();
          selectionCommitted = true;
        }
        void mirror?.mirrorLatest(result.document);
      } catch (error) {
        if (error.code === "REVISION_CONFLICT") {
          const latest = await readState();
          if (ticket === mediaTicket && latest && key === identity()) adoptDocument(latest);
        } else showFailure(error);
        return;
      }
    }
    if (ticket !== mediaTicket || key !== identity()) return;
    const byStep = {};
    for (const { id } of routine.steps) {
      const record = pool[id]?.find((item) => item.id === choices[id]);
      if (record?.blob) byStep[id] = { ...record, url: URL.createObjectURL(record.blob) };
    }
    const hadMedia = Object.keys(activeStepMedia.byStep).length > 0;
    pendingRevokeUrls.push(...Object.values(activeStepMedia.byStep).map((item) => item.url));
    activeStepMedia = { key, byStep };
    if (selectionCommitted || hadMedia || Object.keys(byStep).length) renderCards();
    revokePendingUrls();
  }

  function applyFeedbackMotion() {
    els.html.toggleAttribute("data-reduced-motion", feedback.reduceMotion || systemMotion.matches);
  }

  function visibleImage(url, mimeType) {
    if (!els.html.hasAttribute("data-reduced-motion")) return url;
    return isAnimatedImage(url, mimeType) ? null : url;
  }

  function loadCachedWeather(key) {
    try {
      const raw = localStorage.getItem(key);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed?.locationId === FIXED_LOCATION.id && (parsed.source === undefined || parsed.source === "Open-Meteo")) {
          if (key === WEATHER_CACHE_KEY) {
            const data = routineWeather.normalizeWeatherCache(parsed);
            return data ? { ...data, cached: true } : null;
          }
          if (parsed && typeof parsed === "object" && !Array.isArray(parsed) && typeof parsed.date === "string"
              && parsed.byHour && typeof parsed.byHour === "object" && !Array.isArray(parsed.byHour)) {
            return { ...parsed, cached: true };
          }
        }
      }
    } catch {
      // Ignore cache error
    }
    return null;
  }

  function saveWeatherCache(key, data) {
    try { localStorage.setItem(key, JSON.stringify(data)); }
    catch { /* The live response is still available. */ }
  }

  function attachHoldBehavior(button, duration, progress, onComplete, onTap) {
    let hold = null;
    let timer = 0;
    let frame = 0;
    function reset() {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
      if (cancelHold === reset) cancelHold = null;
      hold = null;
      button.classList.remove("is-holding");
      progress(0);
    }
    function start(kind, id) {
      if (hold || document.hidden) return;
      invalidateInput();
      const startTime = performance.now();
      hold = { kind, id, epoch: inputEpoch };
      cancelHold = reset;
      stampAudio.unlock();
      button.classList.add("is-holding");
      function tick() {
        if (!hold) return;
        progress(Math.min(1, (performance.now() - startTime) / duration));
        frame = requestAnimationFrame(tick);
      }
      tick();
      timer = setTimeout(() => {
        const valid = hold?.epoch === inputEpoch && button.isConnected && !document.hidden;
        reset();
        if (valid) onComplete();
      }, duration);
    }
    function release(kind, id, tapped) {
      if (hold?.kind !== kind || hold.id !== id) return;
      const valid = hold.epoch === inputEpoch && button.isConnected && !document.hidden;
      reset();
      if (tapped && valid) onTap?.();
    }
    button.addEventListener("pointerdown", (event) => {
      if (hold || event.button !== 0 || (event.isTrusted && !event.isPrimary)) return;
      event.preventDefault();
      event.stopPropagation();
      if (onTap && event.pointerType === "mouse") button.focus({ preventScroll: true });
      start("pointer", event.pointerId);
      try { button.setPointerCapture(event.pointerId); } catch { /* Synthetic pointer. */ }
    });
    button.addEventListener("pointermove", (event) => {
      if (hold?.kind !== "pointer" || event.pointerId !== hold.id) return;
      const rect = button.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) reset();
    });
    for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) {
      button.addEventListener(name, (event) => release("pointer", event.pointerId, name === "pointerup"));
    }
    button.addEventListener("keydown", (event) => {
      if (event.key !== " " && event.key !== "Enter") return;
      event.preventDefault();
      if (!event.repeat) start("keyboard", event.key);
    });
    button.addEventListener("keyup", (event) => {
      if (event.key === " " || event.key === "Enter") event.preventDefault();
      release("keyboard", event.key, true);
    });
    button.addEventListener("blur", () => { if (hold?.kind === "keyboard") reset(); });
    button.addEventListener("contextmenu", (event) => event.preventDefault());
    if (onTap) button.addEventListener("click", (event) => {
      if (!event.pointerType && event.detail === 0 && !hold) onTap();
    });
  }

  async function childCommand(type, stepId, renderRevision) {
    if (childWritePending || renderRevision !== board.revision || document.querySelector("dialog[open]")) return;
    if (type === "complete" && (performance.now() < stampInputReadyAt || view.activeStepId !== stepId)) return;
    if (type === "undo" && view.lastDoneStepId !== stepId) return;
    stampAudio.unlock();
    const target = { ...context };
    const keyboard = els.cardsGrid.contains(document.activeElement)
      && document.activeElement.matches(":focus-visible");
    childWritePending = true;
    try {
      const result = await commit({ context: target, expectedRevision: renderRevision, type,
        payload: type === "complete" ? { stepId } : { expectedStepId: stepId } });
      stampInputReadyAt = performance.now() + STAMP_SETTLE_MS;
      if (!sameContext(context, target) || board.revision !== result.document.revision || document.hidden || els.parentDialog.open) return;
      const cardFor = (id) => els.cardsGrid.querySelector('[data-step-id="' + id + '"]');
      const effects = result.effects;
      if (type === "undo") {
        cardFor(stepId)?.classList.add("just-unstamped");
        if (state.soundEnabled) stampAudio.undo();
      } else {
        cardFor(stepId)?.classList.add("just-stamped");
        afterSchool.applyCompletionFeedback(effects);
        if (view.activeStepId) cardFor(view.activeStepId)?.classList.add("next-step-cue");
        if (state.soundEnabled) stampAudio.stamp({ completionCount: feedback.finalJingle ? effects.completionStepIds.length : 0, finale: feedback.finalJingle && effects.playFinale });
      }
      if (keyboard) (cardFor(view.activeStepId || view.lastDoneStepId)?.querySelector("button"))?.focus();
    } catch { /* commit displays the failure on the unchanged run. */ }
    finally { childWritePending = false; }
  }

  function renderClockAndCountdown(refreshLabels = false) {
    const now = new Date();
    const seoulDay = SEOUL_WEATHER_DATE.format(now);
    const timeState = [
      now.getUTCHours(), timely(weatherData?.fetchedAt, now, WEATHER_CACHE_MAX_MS),
      timely(weatherData?.tomorrowFetchedAt ?? weatherData?.fetchedAt, now, WEATHER_CACHE_MAX_MS),
      now <= (weatherData?.tomorrowExpiresAt ?? weatherData?.expiresAt ?? Infinity),
      timely(tomorrowAir?.fetchedAt, now, WEATHER_CACHE_MAX_MS), now <= (tomorrowAir?.expiresAt ?? Infinity),
      now <= (weatherData?.expiresAt ?? Infinity),
      timely(weatherData?.measuredAt, now, CURRENT_MAX_MS), timely(airData?.measuredAt, now, CURRENT_MAX_MS),
    ].join();
    if (weatherDay !== seoulDay || timeState !== weatherTimeState) {
      const changed = weatherDay !== undefined && weatherDay !== seoulDay;
      weatherDay = seoulDay;
      weatherTimeState = timeState;
      renderWeather();
      if (changed) { invalidateInput(); stampAudio.stop(); afterSchool.clearCompletionFeedback(); refreshWeather(); }
    }

    els.clockFace.style.setProperty("--second-angle", `${now.getSeconds() * 6}deg`);
    const minute = Math.floor(now.getTime() / 60_000);
    if (!refreshLabels && minute === clockMinute) return;
    clockMinute = minute;
    afterSchoolPlay.update(context.routineId === "after_school", seoulDateKey(now));

    const h24 = now.getHours();
    const minutes = now.getMinutes();
    const timeLabel = formatKoreanTimeLabel(`${String(h24).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`);
    els.clockFace.setAttribute("aria-label", `현재 시각 ${timeLabel}`);
    els.clockFace.style.setProperty("--hour-angle", `${(h24 % 12) * 30 + minutes / 2}deg`);
    els.clockFace.style.setProperty("--minute-angle", `${minutes * 6}deg`);

    const countdown = computeCountdown(now, state.prepStartTime, state.departureTime);
    els.countdownLabel.textContent = `${state.schoolLabel} 출발까지`;
    els.countdownValue.textContent = countdown.formattedRemaining;
    els.countdownValue.classList.toggle("is-urgent", countdown.remainingMinutes <= 15);
    els.departureBadge.textContent = `출발 ${formatKoreanTimeLabel(state.departureTime)}`;
  }

  function renderTomorrowWeather(forecast, now) {
    const instant = now + 86_400_000;
    const date = SEOUL_WEATHER_DATE.format(instant);
    els.tomorrowDate.dateTime = date;
    els.tomorrowDate.textContent = SEOUL_SHORT_DATE.format(instant);
    const available = forecast?.date === date ? forecast : null;
    const condition = routineWeather.forecastCondition(available?.code);
    const hasRange = [available?.min, available?.max].some(Number.isFinite);
    els.tomorrowIcon.hidden = !condition;
    els.tomorrowIcon.textContent = condition?.emoji ?? "";
    els.tomorrowCondition.textContent = condition?.text ??
      (hasRange ? "날씨 미확인" : weatherPending ? "예보 확인 중" : "예보 확인 불가");
    els.tomorrowRange.hidden = !hasRange;
    for (const [element, value] of [[els.tomorrowLow, available?.min], [els.tomorrowHigh, available?.max]]) {
      element.textContent = Number.isFinite(value) ? `${Math.round(value)}°` : "—";
    }
  }

  function renderWeather() {
    const now = Date.now();
    const afterSchoolMode = context.routineId === "after_school";
    const tomorrowReport = tomorrowController.report();
    const tomorrow = tomorrowReport?.tomorrow;
    const hour = Number(SEOUL_WEATHER_HOUR.format(now));
    const available = timely(weatherData?.fetchedAt, now, WEATHER_CACHE_MAX_MS)
      && (weatherData.expiresAt === undefined || Number.isFinite(weatherData.expiresAt) && now <= weatherData.expiresAt)
      ? weatherData : null;
    const date = SEOUL_WEATHER_DATE.format(now);
    const today = available?.date === date ? available : null;
    const displayInstant = afterSchoolMode ? now + 86_400_000 : now;
    const displayDate = SEOUL_WEATHER_DATE.format(displayInstant);
    const day = afterSchoolMode ? tomorrow : today;
    const previousForecast = available?.tomorrow?.date === date &&
      timely(available.tomorrowFetchedAt ?? available.fetchedAt, now, WEATHER_CACHE_MAX_MS) &&
      now <= (available.tomorrowExpiresAt ?? available.expiresAt ?? Infinity) ? available.tomorrow : null;
    const daily = afterSchoolMode ? tomorrow : today?.daily ?? previousForecast;
    const observed = timely(today?.measuredAt, now, CURRENT_MAX_MS) &&
      SEOUL_WEATHER_DATE.format(today.measuredAt) === date ? today : null;
    const current = afterSchoolMode ? tomorrow?.byHour?.[hour] : observed;
    const cond = routineWeather.forecastCondition(current?.weatherCode);
    const observedAir = timely(airData?.measuredAt, now, CURRENT_MAX_MS) &&
      SEOUL_WEATHER_DATE.format(airData.measuredAt) === date ? airData : null;
    const forecastAir = tomorrowAir?.date === displayDate && timely(tomorrowAir.fetchedAt, now, WEATHER_CACHE_MAX_MS)
      && (tomorrowAir.expiresAt === undefined || Number.isFinite(tomorrowAir.expiresAt) && now <= tomorrowAir.expiresAt)
      ? tomorrowAir : null;
    const measured = afterSchoolMode ? forecastAir?.byHour?.[hour] : observedAir;
    const air = airQualityDisplay(measured?.pm25, measured?.pm10);

    els.datePill.dateTime = displayDate;
    els.datePill.textContent = SEOUL_LONG_DATE.format(displayInstant);
    els.weatherZone.setAttribute("aria-label", afterSchoolMode ? "서울 내일 날씨" : "오늘과 내일 날씨");
    if (afterSchoolMode) {
      const reportTime = report => report ? `${report.cached ? "저장된 예보 · " : ""}조회 ${SEOUL_FETCH_TIME.format(report.fetchedAt)} KST` : "조회 미확인";
      const description = `서울 · Open-Meteo · 내일 ${hour}시 예보 (${displayDate}) · 날씨 ${reportTime(tomorrowReport)} · 미세먼지 ${reportTime(forecastAir)} · 등원 09시 · 하원 16시`;
      els.weatherZone.setAttribute("aria-description", description);
      els.weatherZone.title = description;
    } else {
      els.weatherZone.removeAttribute("aria-description");
      els.weatherZone.removeAttribute("title");
    }
    els.airBadge.className = `air-badge ${air.cls}`;
    els.airGrade.textContent = air.cls || !weatherPending ? air.grade : "확인 중";
    els.airPM25.hidden = !Number.isFinite(measured?.pm25) || measured.pm25 < 0;
    els.airPM25.textContent = els.airPM25.hidden ? "" : `초미세 ${Math.round(measured.pm25)}`;

    els.weatherEmoji.hidden = !cond;
    els.weatherEmoji.textContent = cond?.emoji ?? "";
    els.weatherTemp.hidden = !Number.isFinite(current?.tempC);
    els.weatherTemp.textContent = els.weatherTemp.hidden ? "" : `${Math.round(current.tempC)}°`;
    els.weatherCond.textContent = cond?.text ?? (weatherPending ? "날씨 확인 중" : afterSchoolMode ? "날씨 미확인" : "현재 날씨 미확인");
    els.weatherSource.hidden = afterSchoolMode ? !tomorrowReport?.cached : !(available?.cached || (!today && daily));
    const range = [[daily?.min, "최저"], [daily?.max, "최고"]]
      .filter(([value]) => Number.isFinite(value)).map(([value, label]) => `${label} ${Math.round(value)}°`);
    els.weatherRange.hidden = !range.length;
    els.weatherRange.textContent = range.join(" · ");
    renderTomorrowWeather(tomorrow, now);

    for (const [index, cell] of [...els.hourlyStrip.children].entries()) {
      const temp = day?.hourly?.[index];
      cell.lastElementChild.textContent = Number.isFinite(temp) ? `${Math.round(temp)}°` : "—";
    }
    const temperature = value => Number.isFinite(value) ? `${Math.round(value)}°C` : "미확인";
    for (const [index, hour] of COMMUTE_HOURS.entries()) {
      const forecast = day?.commute?.[hour];
      const card = els.commuteForecasts[index];
      card.feelsLike.textContent = temperature(forecast?.feelsLike);
      card.rain.textContent = Number.isFinite(forecast?.rain) ? `${Math.round(forecast.rain)}%` : "미확인";
    }
  }

  function renderClockArtwork() {
    const theme = THEMES[state.theme];
    const customUrl = visibleImage(state.customImages?.[`mascot_${state.theme}`]);
    setMediaSlot(els.headerMascot, customUrl || theme.defaultMascotUrl, theme.mascotSvg, theme.name);
  }

  function renderProgress() {
    const theme = THEMES[state.theme];
    const doneCount = view.doneCount;
    const activeIdx = routine.steps.findIndex(({ id }) => id === view.activeStepId);
    const pct = Math.max(8, Math.round((doneCount / 4) * 100));

    els.progressFill.style.inlineSize = `${pct}%`;
    els.trackMascot.style.insetInlineStart = `${Math.min(94, pct)}%`;
    els.progressCountPill.textContent = `진행률 ${doneCount} / 4 완료`;

    if (activeIdx === -1) {
      els.cheerBubble.textContent = "🏫 준비 끝! 이제 출발해요!";
    } else {
      const step = STEP_META[activeIdx];
      els.cheerBubble.textContent = `${state.childName}, 같이 '${step.title}' 해볼까?`;
    }

    const mascotUrl = visibleImage(resolveThemeMascotUrl(state));
    renderClockArtwork();
    setMediaSlot(els.trackMascot, mascotUrl || theme.defaultMascotUrl, theme.mascotSvg, theme.name);
    const progress = `${state.theme}:${context.dateKey}:${doneCount}`;
    if (progress !== previousProgress && state.theme === "babyshark" && activeIdx !== -1) {
      els.trackMascot.firstElementChild?.classList.add("swim-forward");
    }
    previousProgress = progress;
    setMediaSlot(els.daycareIcon, null, DAYCARE_SVG, state.schoolLabel);
  }

  function renderCards() {
    const theme = THEMES[state.theme];
    const renderRevision = board.revision;
    const after = context.routineId === "after_school";
    const previousPosters = new Map(actionPosters);
    actionPosters.clear();
    els.cardsGrid.replaceChildren();

    function poster(url, mimeType, blob) {
      if (!isAnimatedImage(url, mimeType)) return url;
      const pending = actionPosters.get(url) ?? previousPosters.get(url) ?? createActionPoster(url, blob);
      actionPosters.set(url, pending);
      return pending;
    }

    routine.steps.forEach((step) => {
      const status = run.steps[step.id];
      const isDone = status === "done";
      const skipped = status === "skipped";
      const isActive = step.id === view.activeStepId;
      const isLastDone = step.id === view.lastDoneStepId;
      const card = document.createElement("article");
      card.className = "step-card";
      card.dataset.stepId = step.id;
      card.dataset.stepState = status;
      card.classList.add(isDone ? "is-done" : skipped ? "is-skipped" : isActive ? "is-active" : "is-locked");
      if (isActive) card.setAttribute("aria-current", "step");
      const statusText = isDone ? "완료" : skipped ? "오늘은 생략" : isActive ? "지금 할 일" : "순서 기다리는 중";
      card.setAttribute("aria-label", step.title + ", " + statusText);

      const head = document.createElement("div");
      head.className = "step-card-head";
      const badge = document.createElement("span");
      badge.className = "step-num-badge";
      badge.textContent = isDone ? "✓" : String(step.number);

      const helper = document.createElement("div");
      helper.className = "active-helper";
      const speech = document.createElement("span");
      speech.className = "active-speech";
      speech.textContent = after
        ? (isActive ? "지금" : isDone ? "✓ 완료" : skipped ? "— 생략" : "대기")
        : "지금 할 일";
      const miniMascot = document.createElement("div");
      miniMascot.className = "mini-mascot";
      const mascotUrl = visibleImage(resolveThemeMascotUrl(state));
      setMediaSlot(miniMascot, mascotUrl || theme.defaultMascotUrl, theme.mascotSvg, theme.name);
      helper.append(speech, miniMascot);
      head.append(badge, helper);

      const artWrap = document.createElement("div");
      artWrap.className = "step-art-wrap";
      const art = document.createElement("div");
      art.className = "step-art";
      const pooledMedia = activeStepMedia.key === identity() ? activeStepMedia.byStep[step.id] : null;
      const pooledUrl = pooledMedia?.url;
      const fixedUrl = after ? board.afterSchoolImagesByTheme?.[state.theme]?.[step.id] || board.afterSchoolImages[step.id]
        : state.customImages[step.id];
      const stepMediaUrl = theme.preferThemeMedia ? pooledUrl || fixedUrl : fixedUrl || pooledUrl;
      const fallbackUrl = stepMediaUrl === pooledUrl ? fixedUrl : pooledUrl;
      const svg = after ? afterSchool.afterSchoolArt(step.id) : STEP_ILLUSTRATIONS[step.id];
      const pooled = Boolean(pooledUrl && stepMediaUrl === pooledUrl);
      const mimeType = pooled ? pooledMedia.mimeType : undefined;
      const animate = isActive && !els.html.hasAttribute("data-reduced-motion");
      if (animate || !(isAnimatedImage(stepMediaUrl, mimeType) || isAnimatedImage(fallbackUrl))) {
        setMediaSlot(art, stepMediaUrl, svg, step.title, fallbackUrl);
      } else {
        setMediaSlot(art, null, svg, step.title);
        Promise.all([poster(stepMediaUrl, mimeType, pooled ? pooledMedia.blob : null), poster(fallbackUrl)])
          .then(([image, fallback]) => {
            if (art.isConnected) setMediaSlot(art, image || fallback, svg, step.title, image ? fallback : null);
          });
      }

      const stampOverlay = document.createElement("div");
      stampOverlay.className = "stamp-overlay";
      const stampInner = document.createElement("div");
      stampInner.className = "stamp-badge-inner";
      setStampSlot(stampInner, visibleImage(resolveThemeStampUrl(state)), mascotUrl, theme);
      stampOverlay.appendChild(stampInner);
      artWrap.append(art, stampOverlay);

      const title = document.createElement("h2");
      title.className = "step-title";
      title.textContent = step.title;

      const actionSlot = document.createElement("div");
      actionSlot.className = "step-action-slot";

      if (isActive) {
        const ctaBtn = document.createElement("button");
        ctaBtn.type = "button";
        ctaBtn.className = "stamp-cta-btn";
        ctaBtn.textContent = "👆 완료! 도장 찍기";
        if (after) ctaBtn.setAttribute("aria-label", step.title + " 완료! 도장 찍기");
        let pressed = null;
        ctaBtn.addEventListener("pointerdown", (event) => {
          if (event.button !== 0 || event.isTrusted && !event.isPrimary || performance.now() < stampInputReadyAt) return;
          pressed = { id: event.pointerId, epoch: inputEpoch };
          stampAudio.unlock();
        });
        const cancelPress = (event) => { if (pressed?.id === event.pointerId) pressed = null; };
        ctaBtn.addEventListener("pointercancel", cancelPress);
        // Touch releases implicit capture before click; only cancel while the finger is still down.
        ctaBtn.addEventListener("pointerleave", (event) => { if (event.buttons) cancelPress(event); });
        ctaBtn.addEventListener("click", (event) => {
          if (event.pointerType && (event.pointerId !== pressed?.id || pressed.epoch !== inputEpoch)) return;
          pressed = null;
          event.stopPropagation();
          void childCommand("complete", step.id, renderRevision);
        });
        actionSlot.appendChild(ctaBtn);
      } else if (isLastDone) {
        const undoBtn = document.createElement("button");
        undoBtn.type = "button";
        undoBtn.className = "undo-hold-btn";
        undoBtn.setAttribute("aria-label", `${step.title} 도장 취소 (1.5초 길게 누르기)`);

        const fill = document.createElement("span");
        fill.className = "undo-hold-fill";
        const label = document.createElement("span");
        label.className = "undo-hold-label";
        label.textContent = "↩ 도장 취소 (1.5초 꾹)";
        undoBtn.append(fill, label);

        attachHoldBehavior(
          undoBtn,
          UNDO_HOLD_MS,
          (ratio) => {
            fill.style.inlineSize = `${Math.round(ratio * 100)}%`;
            label.textContent = ratio > 0.05 ? "취소하는 중... 계속 꾹!" : "↩ 도장 취소 (1.5초 꾹)";
          },
          () => {
            void childCommand("undo", step.id, renderRevision);
          }
        );
        actionSlot.appendChild(undoBtn);
      } else if (isDone) {
        const doneCap = document.createElement("span");
        doneCap.className = "done-caption";
        doneCap.textContent = theme.stampTitle;
        actionSlot.appendChild(doneCap);
      } else {
        const lockCap = document.createElement("span");
        lockCap.className = "locked-caption";
        lockCap.textContent = skipped ? "오늘은 생략" : "순서 기다리는 중";
        actionSlot.appendChild(lockCap);
      }

      card.append(head, artWrap);
      if (!after) card.append(title);
      card.append(actionSlot);
      els.cardsGrid.appendChild(card);
    });
    revokePendingUrls();
  }

  function renderAll() {
    els.html.setAttribute("data-theme", state.theme);
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.content = THEMES[state.theme].themeColor;
    els.cardsGrid.setAttribute("aria-label", routine.label + (context.routineId === "morning" ? " 준비 4단계" : " 정리 4단계"));
    afterSchool.applyRoutineShell({ context, view, themeId: state.theme, announce: true });
    renderClockAndCountdown(true);
    renderWeather();
    if (context.routineId === "morning") renderProgress();
    else renderClockArtwork();
    renderCards();
    if (mediaKey !== identity()) void updateMedia().catch(() => { /* Built-in and fixed illustrations remain available. */ });
  }

  function refreshWeather() {
    if (weatherPending) return weatherPending;
    const requestDay = seoulDateKey();
    const target = tomorrowController.beginRequest();
    const { lat, lon } = FIXED_LOCATION;
    const forecastUrl =
      `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}` +
      `&current=temperature_2m,weather_code&hourly=temperature_2m,apparent_temperature,precipitation_probability,weather_code` +
      `&daily=temperature_2m_max,temperature_2m_min,weather_code&temperature_unit=celsius&timezone=Asia%2FSeoul&forecast_days=2`;
    const airUrl =
      `https://air-quality-api.open-meteo.com/v1/air-quality?latitude=${lat}&longitude=${lon}` +
      `&current=pm10,pm2_5&hourly=pm10,pm2_5&timezone=Asia%2FSeoul&forecast_days=2`;

    async function readWeather(url) {
      const response = await fetch(url, { signal: AbortSignal.timeout(6000) });
      if (!response.ok) throw new Error("Weather fetch failed");
      return response.json();
    }

    const updateForecast = readWeather(forecastUrl).then(payload => {
      if (!routineWeather.validPayload(payload) ||
          (!payload.current && !payload.daily && !payload.hourly)) {
        throw new Error("Weather payload missing");
      }
      const fetchedAt = Date.now();
      if (requestDay !== seoulDateKey(new Date(fetchedAt))) { tomorrowController.fail(target); return; }
      tomorrowController.update({ forecast: payload, fetchedAt, target });
      const report = tomorrowController.report();
      weatherData = { ...routineWeather.normalizeTodayForecast(payload, requestDay, fetchedAt), locationId: FIXED_LOCATION.id,
        tomorrow: report?.tomorrow, tomorrowFetchedAt: report?.fetchedAt, tomorrowExpiresAt: report?.expiresAt };
      saveWeatherCache(WEATHER_CACHE_KEY, weatherData);
    }).catch(() => { tomorrowController.fail(target); if (weatherData) weatherData.cached = true; });
    const updateAir = readWeather(airUrl).then(payload => {
      const fetchedAt = Date.now();
      if (requestDay !== seoulDateKey(new Date(fetchedAt))) return;
      if (!routineWeather.validPayload(payload)) {
        throw new Error("Air quality payload missing");
      }
      airData = routineWeather.currentConditions(payload);
      const forecast = routineWeather.normalizeTomorrowAir(payload, fetchedAt);
      if (Object.values(forecast.byHour).some(row => Number.isFinite(row?.pm10) || Number.isFinite(row?.pm25))) {
        tomorrowAir = { ...forecast, source: "Open-Meteo", locationId: FIXED_LOCATION.id, fetchedAt };
        saveWeatherCache(AIR_FORECAST_CACHE_KEY, tomorrowAir);
      } else if (tomorrowAir) {
        tomorrowAir.cached = true;
      }
    }).catch(() => {
      airData = null;
      if (tomorrowAir) tomorrowAir.cached = true;
    });
    weatherPending = Promise.allSettled([updateForecast, updateAir]).then(() => {
      weatherPending = null;
      renderWeather();
      if (requestDay !== seoulDateKey()) refreshWeather();
    });
    renderWeather();
    return weatherPending;
  }

  const tomorrowController = routineWeather.createRoutineWeatherController({
    positionKey: FIXED_LOCATION.id, cache: weatherData && {
      ...weatherData, fetchedAt: weatherData.tomorrowFetchedAt ?? weatherData.fetchedAt,
      expiresAt: weatherData.tomorrowExpiresAt ?? weatherData.expiresAt,
    },
  });

  const mirrorLabels = {
    REVISION_CONFLICT: "다른 기기에서 서버 사본이 바뀌었습니다.",
    MISSING_BASELINE: "서버에 이미 사본이 있습니다.",
    INVALID_STATE: "서버가 이 형식의 사본을 받지 못했습니다.",
    PAYLOAD_TOO_LARGE: "그림을 포함한 사본이 서버 저장 한도를 넘었습니다.",
    STATE_WRITE_FAILED: "서버에서 사본을 저장하지 못했습니다.",
    MIRROR_UNAVAILABLE: "서버 사본을 확인하지 못했습니다.",
  };
  function mirrorStatus() {
    const status = mirror?.getStatus() || {};
    const message = status.paused
      ? (mirrorLabels[status.error] || "서버 사본 저장이 중지되었습니다.")
      : status.available ? "이 기기의 진행을 로컬 서버에도 저장합니다." : "진행은 이 기기에 저장됩니다.";
    return { ...status, message, retryable: status.paused };
  }
  mirror = createLocalStateSync({
    storage: { readDocument: readState, readMirrorMetadata: readMirrorMeta, writeMirrorMetadata: writeMirrorMeta,
      restoreInitial: ({ initializationToken, state }) => restoreInitialState(initializationToken, state) },
    validateDocument: validateStateV2,
    migrateLegacyState: (legacy) => migrateLegacyV1(JSON.stringify(legacy), null, null, seoulDateKey(), defaults),
    onStatus: () => {
      const status = mirrorStatus();
      const note = document.getElementById("mirror-status");
      const retry = document.getElementById("btn-retry-mirror");
      if (note) note.textContent = status.message;
      if (retry) retry.hidden = !status.retryable;
    },
  });
  editor = createRoutineSettings({
    getDocument: () => board, getContext: () => context, commit,
    onClose: () => els.parentDialog.close(),
    getMirrorStatus: mirrorStatus, onRetryMirror: () => mirror.syncNow(),
    onMediaChange: async (target, { reason } = {}) => {
      if (!sameContext(target, context) || state.theme !== target.themeId) return;
      if (reason !== "fixed-image") await updateMedia();
    },
    onPreviewSound: (kind, { feedback, doneCount }) => {
      stampAudio.unlock();
      if (kind === "undo") stampAudio.undo();
      else stampAudio.stamp({ completionCount: kind === "final" && feedback.finalJingle ? (doneCount === 3 ? 3 : 4) : 0,
        finale: kind === "final" && feedback.finalJingle });
    },
  });

  setupClockExpansion(els.clockFace);

  /* ---------- Event Wiring ---------- */
  // Strict child-lock guards on the main canvas
  document.addEventListener("contextmenu", (e) => {
    if (!els.parentDialog.open) e.preventDefault();
  });
  document.addEventListener("selectstart", (e) => {
    if (!els.parentDialog.open) e.preventDefault();
  });

  const checkShellVersion = setupShellUpdates(els);

  // Parent Lock: 3.0s continuous press on top-right 🔒
  attachHoldBehavior(
    els.parentLockBtn,
    PARENT_HOLD_MS,
    (ratio) => {
      const circumference = 126;
      els.parentHoldRing.style.strokeDashoffset = String(circumference * (1 - ratio));
    },
    () => {
      invalidateInput();
      stampAudio.stop();
      afterSchool.clearCompletionFeedback();
      void editor.open().then(() => {
        checkShellVersion();
        if (boardError || initial.recovery?.length) els.saveStatusNote.textContent = boardError || "기존 기록 일부를 확인해 주세요. 원본은 이 기기에 보관했습니다.";
      });
    }
  );

  // The touch that opened the dialog must finish without dismissing it.
  const isOutsideParentDialog = (e) => {
    const rect = els.parentDialog.getBoundingClientRect();
    return e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom;
  };
  let backdropPointerId = null;
  els.parentDialog.addEventListener("pointerdown", (e) => {
    backdropPointerId = isOutsideParentDialog(e) ? e.pointerId : null;
  });
  els.parentDialog.addEventListener("pointerup", (e) => {
    const startedOnBackdrop = backdropPointerId === e.pointerId;
    backdropPointerId = null;
    if (startedOnBackdrop && isOutsideParentDialog(e)) els.parentDialog.close();
  });

  els.parentDialog.addEventListener("close", () => {
    stampAudio.stop();
    backdropPointerId = null;
    els.parentDialog.returnValue = "";
    els.parentLockBtn.focus();
  });

  els.btnFullscreen.addEventListener("click", async () => {
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen();
      } else {
        await document.exitFullscreen();
      }
    } catch {
      els.saveStatusNote.textContent = "브라우저 메뉴의 '홈 화면에 추가'를 쓰면 전체화면으로 고정됩니다.";
    }
  });

  async function requestWakeLock() {
    try {
      if ("wakeLock" in navigator && !wakeLockSentinel) {
        wakeLockSentinel = await navigator.wakeLock.request("screen");
        wakeLockSentinel.addEventListener("release", () => {
          wakeLockSentinel = null;
        });
      }
    } catch {
      // Ignore if wakeLock denied
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      requestWakeLock();
      renderClockAndCountdown(true);
    } else {
      stampAudio.stop();
      invalidateInput();
      afterSchool.clearCompletionFeedback();
    }
  });

  window.addEventListener("blur", invalidateInput);
  window.addEventListener("resize", invalidateInput);
  document.addEventListener("beforetoggle", (event) => {
    if (event.target.matches?.("dialog") && event.newState === "open") {
      invalidateInput();
      stampAudio.stop();
      afterSchool.clearCompletionFeedback();
    }
  }, true);
  window.addEventListener("pagehide", (event) => {
    stampAudio.stop();
    invalidateInput();
    if (!event.persisted) {
      ++mediaTicket;
      revokeUrls(Object.values(activeStepMedia.byStep).map((item) => item.url));
      revokePendingUrls();
      stopSubscription();
    }
  });

  systemMotion.addEventListener("change", () => {
    applyFeedbackMotion();
    renderAll();
  });
  applyFeedbackMotion();
  renderAll();
  if (bootError) showFailure(bootError);
  const stopSubscription = subscribeToState(({ document: latest, error }) => {
    if (error) { showFailure(error); return; }
    if (latest.revision <= board.revision) return;
    stampAudio.stop();
    const selection = JSON.stringify(run.mediaSelectionByTheme[state.theme]);
    adoptDocument(latest);
    if (selection !== JSON.stringify(run.mediaSelectionByTheme[state.theme])) void updateMedia().catch(() => {});
    if (els.parentDialog.open) void editor.render();
  });
  if (!bootError) {
    void mirror.bootstrapLocalMirror({ eligibleForRestore: !!initial.bootstrapToken, initializationToken: initial.bootstrapToken })
      .then((result) => {
        if (result.restored && result.document.revision >= board.revision) {
          const day = initial.context.dateKey;
          adoptDocument(result.document, { dateKey: day, routineId: result.document.days[day].lastSelectedRoutineId });
        }
      });
  }
  refreshWeather();
  requestWakeLock();
  setInterval(renderClockAndCountdown, 1000);
  setInterval(refreshWeather, 15 * 60 * 1000);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshWeather();
  });
}

if (typeof document !== "undefined") {
  initDashboardApp();
}
