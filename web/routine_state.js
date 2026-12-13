import { FIXED_LOCATION } from "./assets.js?release=v43";
import { AFTER_SCHOOL_STEP_IDS, MORNING_STEP_IDS, ROUTINE_IDS, THEME_IDS, getRoutine } from "./routines.js?release=v43";

const PREFERENCE_KEYS = ["theme", "childName", "schoolLabel", "departureTime", "prepStartTime",
  "location", "soundEnabled", "ttsEnabled", "customImages"];
const AFTER_SETTING_KEYS = ["theme", "childName", "soundEnabled", "ttsEnabled", "feedback", "customImages"];
const FEEDBACK_KEYS = ["finalJingle", "reduceMotion"];
const SHARED_IMAGE_KEYS = ["mascot", "stamp", ...THEME_IDS.flatMap((id) => [`mascot_${id}`, `stamp_${id}`])];
const IMAGE_KEYS = [...SHARED_IMAGE_KEYS, ...MORNING_STEP_IDS];
const IMAGE_PATTERN = /^data:image\/[A-Za-z0-9.+-]+(?:;[^,\r\n]*)?,[^\r\n]*$/;
const TIME_PATTERN = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;
const SEOUL_DATE = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
});
const object = (value) => value !== null && typeof value === "object"
  && (Object.getPrototypeOf(value) === Object.prototype || Object.getPrototypeOf(value) === null);
const text = (value, min, max) => typeof value === "string" && [...value].length >= min && [...value].length <= max;
const revision = (value) => Number.isSafeInteger(value) && value >= 0;

export function routineError(code, details = {}) {
  return Object.assign(new Error(code), { code, ...details });
}
function check(condition, code = "INVALID_STORED_STATE") {
  if (!condition) throw routineError(code);
}
function keys(value, allowed, required = allowed, code = "INVALID_STORED_STATE") {
  check(object(value) && Object.keys(value).every((key) => allowed.includes(key))
    && required.every((key) => Object.hasOwn(value, key)), code);
}
export function isValidDateKey(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split("-").map(Number);
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  return year >= 1 && year <= 9999 && date.getUTCFullYear() === year
    && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}
export function seoulDateKey(now = new Date()) {
  check(now instanceof Date || typeof now === "number"
    || (typeof now === "string" && now.trim().length > 0), "INVALID_COMMAND");
  const date = now instanceof Date ? now : new Date(now);
  check(Number.isFinite(date.getTime()), "INVALID_COMMAND");
  const parts = Object.fromEntries(SEOUL_DATE.formatToParts(date).map(({ type, value }) => [type, value]));
  const result = `${parts.year.padStart(4, "0")}-${parts.month}-${parts.day}`;
  check(isValidDateKey(result), "INVALID_COMMAND");
  return result;
}
function image(value, dataOnly = false) {
  return value === null || (typeof value === "string" && value.length <= 2_000_000
    && (!dataOnly || IMAGE_PATTERN.test(value)));
}
// Legacy customImages may contain arbitrary strings. Preserve the source but never fetch them.
export function storedImageUrl(value) {
  return image(value, true) ? value : null;
}
function imageMap(value, allowed, required = [], dataOnly = false, code) {
  keys(value, allowed, required, code);
  check(Object.values(value).every((entry) => image(entry, dataOnly)), code);
}
function feedback(value, code) {
  keys(value, FEEDBACK_KEYS, FEEDBACK_KEYS, code);
  check(Object.values(value).every((entry) => typeof entry === "boolean"), code);
}
function preferences(value, afterSchool = false, code) {
  keys(value, afterSchool ? AFTER_SETTING_KEYS : PREFERENCE_KEYS, undefined, code);
  check(THEME_IDS.includes(value.theme) && text(value.childName, 1, 20)
    && typeof value.soundEnabled === "boolean" && typeof value.ttsEnabled === "boolean", code);
  imageMap(value.customImages, afterSchool ? SHARED_IMAGE_KEYS : IMAGE_KEYS, [], false, code);
  if (afterSchool) feedback(value.feedback, code);
  else {
    check(text(value.schoolLabel, 1, 20) && TIME_PATTERN.test(value.departureTime)
      && typeof value.departureTime === "string" && TIME_PATTERN.test(value.prepStartTime)
      && typeof value.prepStartTime === "string", code);
    keys(value.location, ["id", "name", "lat", "lon"], undefined, code);
    check(text(value.location.id, 1, 32) && text(value.location.name, 1, 40)
      && Number.isFinite(value.location.lat) && Math.abs(value.location.lat) <= 90
      && Number.isFinite(value.location.lon) && Math.abs(value.location.lon) <= 180, code);
  }
}
function selection(value, stepIds, code) {
  keys(value, stepIds, [], code);
  check(Object.values(value).every((id) => id === null
    || (typeof id === "string" && id.length > 0 && !/^(blob|data):/i.test(id))), code);
}
export function validateStateV2(document, code = "INVALID_STORED_STATE") {
  const required = ["schemaVersion", "revision", "legacyV1Imported", "preferences", "feedback", "afterSchoolImages", "days"];
  keys(document, [...required, "afterSchoolSettings", "afterSchoolImagesByTheme"], required, code);
  check(document.schemaVersion === 2 && revision(document.revision) && typeof document.legacyV1Imported === "boolean", code);
  preferences(document.preferences, false, code);
  feedback(document.feedback, code);
  if (Object.hasOwn(document, "afterSchoolSettings")) preferences(document.afterSchoolSettings, true, code);
  imageMap(document.afterSchoolImages, AFTER_SCHOOL_STEP_IDS, AFTER_SCHOOL_STEP_IDS, true, code);
  if (Object.hasOwn(document, "afterSchoolImagesByTheme")) {
    keys(document.afterSchoolImagesByTheme, THEME_IDS, [], code);
    Object.values(document.afterSchoolImagesByTheme).forEach((map) => imageMap(map, AFTER_SCHOOL_STEP_IDS, [], true, code));
  }
  check(object(document.days), code);
  for (const [dateKey, day] of Object.entries(document.days)) {
    check(isValidDateKey(dateKey), code);
    keys(day, ["lastSelectedRoutineId", ...ROUTINE_IDS], undefined, code);
    check(ROUTINE_IDS.includes(day.lastSelectedRoutineId), code);
    for (const routineId of ROUTINE_IDS) {
      const run = day[routineId];
      const ids = getRoutine(routineId).steps.map((step) => step.id);
      keys(run, ["steps", "doneOrder", "finaleClaimed", "mediaSelectionByTheme"], undefined, code);
      keys(run.steps, ids, undefined, code);
      for (const [id, status] of Object.entries(run.steps)) {
        check(["pending", "done"].includes(status)
          || (routineId === "after_school" && id === "outerwear_away" && status === "skipped"), code);
      }
      check(Array.isArray(run.doneOrder) && new Set(run.doneOrder).size === run.doneOrder.length
        && run.doneOrder.every((id) => ids.includes(id) && run.steps[id] === "done")
        && run.doneOrder.length === ids.filter((id) => run.steps[id] === "done").length
        && typeof run.finaleClaimed === "boolean", code);
      keys(run.mediaSelectionByTheme, THEME_IDS, [], code);
      Object.values(run.mediaSelectionByTheme).forEach((map) => selection(map, ids, code));
    }
  }
  return document;
}
export const validateStoredState = validateStateV2;
export function emptyEffects() {
  return { stampStepId: null, undoStepId: null, completionStepIds: [], playFinale: false };
}
export function createDay() {
  return {
    lastSelectedRoutineId: "morning",
    ...Object.fromEntries(ROUTINE_IDS.map((id) => [id, {
      steps: Object.fromEntries(getRoutine(id).steps.map((step) => [step.id, "pending"])),
      doneOrder: [], finaleClaimed: false, mediaSelectionByTheme: {},
    }])),
  };
}
export function getRoutineSettings(document, routineId) {
  getRoutine(routineId);
  if (routineId === "morning") return { ...structuredClone(document.preferences), feedback: structuredClone(document.feedback) };
  if (Object.hasOwn(document, "afterSchoolSettings")) return structuredClone(document.afterSchoolSettings);
  const source = document.preferences;
  return {
    theme: source.theme, childName: source.childName, soundEnabled: source.soundEnabled,
    ttsEnabled: source.ttsEnabled, feedback: structuredClone(document.feedback),
    customImages: Object.fromEntries(Object.entries(source.customImages).filter(([key]) => SHARED_IMAGE_KEYS.includes(key))),
  };
}
export function getRunView(document, context) {
  validateStateV2(document);
  validateContext(context);
  const run = document.days[context.dateKey]?.[context.routineId];
  check(run, "INVALID_COMMAND");
  return runView(run, context.routineId);
}
function runView(run, routineId) {
  const ids = getRoutine(routineId).steps.map((step) => step.id);
  const doneCount = ids.filter((id) => run.steps[id] === "done").length;
  const skippedCount = ids.filter((id) => run.steps[id] === "skipped").length;
  return {
    activeStepId: ids.find((id) => run.steps[id] === "pending") ?? null,
    lastDoneStepId: run.doneOrder.at(-1) ?? null, doneCount, skippedCount,
    isComplete: doneCount + skippedCount === ids.length,
  };
}
function validateContext(context) {
  keys(context, ["dateKey", "routineId"], undefined, "INVALID_COMMAND");
  check(isValidDateKey(context.dateKey) && ROUTINE_IDS.includes(context.routineId), "INVALID_COMMAND");
}
export function reduceRoutineCommand(document, command, today) {
  validateStateV2(document);
  const code = "INVALID_COMMAND";
  keys(command, ["context", "expectedRevision", "type", "payload"], undefined, code);
  validateContext(command.context);
  check(revision(command.expectedRevision), code);
  if (command.expectedRevision !== document.revision) throw routineError("REVISION_CONFLICT", { document: structuredClone(document) });
  const { context, type, payload } = command;
  const next = structuredClone(document);
  const effects = emptyEffects();
  if (type === "selectRoutine") {
    keys(payload, [], [], code);
    next.days[context.dateKey] ??= createDay();
    next.days[context.dateKey].lastSelectedRoutineId = context.routineId;
  } else {
    if (!Object.hasOwn(next.days, context.dateKey) && context.dateKey === today
        && ["updatePreferences", "setCoatSkipped", "resetRoutine", "setMediaSelection"].includes(type)) {
      next.days[today] = createDay();
    }
    check(Object.hasOwn(next.days, context.dateKey), code);
    const run = next.days[context.dateKey][context.routineId];
    const view = runView(run, context.routineId);
    if (type === "complete") {
      keys(payload, ["stepId"], undefined, code);
      check(view.activeStepId !== null && payload.stepId === view.activeStepId, code);
      run.steps[payload.stepId] = "done";
      run.doneOrder.push(payload.stepId);
      effects.stampStepId = payload.stepId;
      if (runView(run, context.routineId).isComplete) {
        effects.completionStepIds = getRoutine(context.routineId).steps.map((step) => step.id).filter((id) => run.steps[id] === "done");
        effects.playFinale = !run.finaleClaimed;
        run.finaleClaimed = true;
      }
    } else if (type === "undo") {
      keys(payload, ["expectedStepId"], undefined, code);
      check(view.lastDoneStepId !== null && payload.expectedStepId === view.lastDoneStepId, code);
      run.steps[run.doneOrder.pop()] = "pending";
      effects.undoStepId = payload.expectedStepId;
    } else if (type === "setCoatSkipped") {
      keys(payload, ["skipped"], undefined, code);
      check(context.routineId === "after_school" && typeof payload.skipped === "boolean"
        && run.steps.outerwear_away === (payload.skipped ? "pending" : "skipped"), code);
      run.steps.outerwear_away = payload.skipped ? "skipped" : "pending";
    } else if (type === "resetRoutine") {
      keys(payload, [], [], code);
      Object.keys(run.steps).forEach((id) => { run.steps[id] = "pending"; });
      run.doneOrder = [];
    } else if (type === "setMediaSelection") {
      keys(payload, ["themeId", "selection"], undefined, code);
      check(THEME_IDS.includes(payload.themeId), code);
      selection(payload.selection, getRoutine(context.routineId).steps.map((step) => step.id), code);
      run.mediaSelectionByTheme[payload.themeId] = {
        ...run.mediaSelectionByTheme[payload.themeId], ...structuredClone(payload.selection),
      };
    } else if (type === "updatePreferences") {
      keys(payload, ["preferencesPatch", "feedbackPatch", "afterSchoolImagesPatch", "afterSchoolThemeImagePatch"],
        ["preferencesPatch", "feedbackPatch", "afterSchoolImagesPatch"], code);
      const after = context.routineId === "after_school";
      const allowed = after ? AFTER_SETTING_KEYS.filter((key) => key !== "feedback") : PREFERENCE_KEYS;
      keys(payload.preferencesPatch, allowed, [], code);
      keys(payload.feedbackPatch, FEEDBACK_KEYS, [], code);
      imageMap(payload.afterSchoolImagesPatch, AFTER_SCHOOL_STEP_IDS, [], true, code);
      check(after || Object.keys(payload.afterSchoolImagesPatch).length === 0, code);
      if (!Object.hasOwn(next, "afterSchoolSettings")) next.afterSchoolSettings = getRoutineSettings(document, "after_school");
      const target = after ? next.afterSchoolSettings : next.preferences;
      const patch = structuredClone(payload.preferencesPatch);
      if (Object.hasOwn(patch, "customImages")) {
        imageMap(patch.customImages, after ? SHARED_IMAGE_KEYS : IMAGE_KEYS, [], false, code);
        patch.customImages = { ...target.customImages, ...patch.customImages };
      }
      Object.assign(target, patch);
      Object.assign(after ? next.afterSchoolSettings.feedback : next.feedback, payload.feedbackPatch);
      Object.assign(next.afterSchoolImages, payload.afterSchoolImagesPatch);
      if (Object.hasOwn(payload, "afterSchoolThemeImagePatch")) {
        check(after && Object.keys(payload.afterSchoolImagesPatch).length === 0, code);
        const slot = payload.afterSchoolThemeImagePatch;
        keys(slot, ["themeId", "stepId", "value"], undefined, code);
        check(THEME_IDS.includes(slot.themeId) && AFTER_SCHOOL_STEP_IDS.includes(slot.stepId) && image(slot.value, true), code);
        next.afterSchoolImagesByTheme ??= {};
        next.afterSchoolImagesByTheme[slot.themeId] ??= {};
        next.afterSchoolImagesByTheme[slot.themeId][slot.stepId] = slot.value;
      }
    } else throw routineError(code);
  }
  validateStateV2(next, code);
  return { document: next, context: { ...context }, revision: next.revision, effects };
}

function parseLegacy(raw) {
  if (typeof raw !== "string") return object(raw) ? raw : {};
  try { const parsed = JSON.parse(raw); return object(parsed) ? parsed : {}; } catch { return {}; }
}
export function migrateLegacyV1(rawState, rawFeedback, celebrationDay, today, legacyDefaults = {}) {
  check(isValidDateKey(today), "INVALID_COMMAND");
  const raw = parseLegacy(rawState);
  const base = {
    theme: "babyshark", childName: "친구야", schoolLabel: "어린이집", departureTime: "08:50", prepStartTime: "07:50",
    location: structuredClone(FIXED_LOCATION), soundEnabled: true, ttsEnabled: true,
    customImages: Object.fromEntries(IMAGE_KEYS.map((key) => [key, null])),
  };
  // Callers may supply protected legacy defaults without importing app.js here.
  for (const source of [parseLegacy(legacyDefaults), raw]) {
    for (const key of PREFERENCE_KEYS) {
      if (key === "location" || key === "customImages" || !Object.hasOwn(source, key)) continue;
      const candidate = { ...base, [key]: source[key] };
      if (key === "childName" && typeof source[key] === "string") {
        candidate[key] = source[key].trim().slice(0, 20);
        if (!candidate[key] || candidate[key] === "우리 딸") candidate[key] = base.childName;
      }
      try { preferences(candidate); base[key] = candidate[key]; } catch { /* Keep validated defaults. */ }
    }
    if (object(source.customImages)) {
      for (const key of IMAGE_KEYS) {
        const value = source.customImages[key];
        if (Object.hasOwn(source.customImages, key) && image(value)) {
          base.customImages[key] = key.startsWith("mascot") && typeof value === "string"
            && /^data:image\/svg\+xml[;,]/i.test(value) ? null : value;
        }
      }
    }
  }
  const document = {
    schemaVersion: 2, revision: 0, legacyV1Imported: rawState !== null && rawState !== undefined,
    preferences: base, feedback: { finalJingle: true, reduceMotion: false },
    afterSchoolImages: Object.fromEntries(AFTER_SCHOOL_STEP_IDS.map((id) => [id, null])), days: { [today]: createDay() },
  };
  const oldFeedback = parseLegacy(rawFeedback);
  FEEDBACK_KEYS.forEach((key) => { if (typeof oldFeedback[key] === "boolean") document.feedback[key] = oldFeedback[key]; });
  if (isValidDateKey(raw.lastStampedDate)) {
    document.days[raw.lastStampedDate] ??= createDay();
    const run = document.days[raw.lastStampedDate].morning;
    if (Array.isArray(raw.stepsCompleted) && raw.stepsCompleted.length === 4) {
      MORNING_STEP_IDS.forEach((id, index) => {
        if (raw.stepsCompleted[index] === true) { run.steps[id] = "done"; run.doneOrder.push(id); }
      });
    }
  }
  if (isValidDateKey(celebrationDay)) {
    document.days[celebrationDay] ??= createDay();
    document.days[celebrationDay].morning.finaleClaimed = true;
  }
  document.afterSchoolSettings = getRoutineSettings(document, "after_school");
  return validateStateV2(document);
}
