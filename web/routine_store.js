import {
  createDay, emptyEffects, isValidDateKey, migrateLegacyV1, reduceRoutineCommand, routineError, seoulDateKey, validateStateV2,
} from "./routine_state.js?release=v43";

export const STATE_DB_NAME = "family_dashboard_state_v2";
export const STATE_DB_VERSION = 1;
export const DOCUMENTS_STORE = "documents";
const CHANNEL_NAME = "family_dashboard_state_v2_changes";
const LEGACY_KEYS = ["family_dashboard_state_v1", "family_dashboard_stamp_feedback_v1", "family_dashboard_stamp_celebration_day"];
const STORAGE_ERROR = () => routineError("STORAGE_WRITE_FAILED");

function openDatabase() {
  return new Promise((resolve, reject) => {
    let request;
    let blocked = false;
    try { request = globalThis.indexedDB.open(STATE_DB_NAME, STATE_DB_VERSION); }
    catch { reject(STORAGE_ERROR()); return; }
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(DOCUMENTS_STORE)) request.result.createObjectStore(DOCUMENTS_STORE);
    };
    request.onerror = () => reject(STORAGE_ERROR());
    request.onblocked = () => { blocked = true; reject(STORAGE_ERROR()); };
    request.onsuccess = () => {
      const db = request.result;
      if (blocked) { db.close(); return; }
      db.onversionchange = () => db.close();
      resolve(db);
    };
  });
}

// Work and all request callbacks are synchronous: no network/await inside a live IDB transaction.
async function defaultTransact(mode, work, options) {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    let transaction;
    let result;
    let failure;
    try { transaction = db.transaction(DOCUMENTS_STORE, mode, options); }
    catch { db.close(); reject(STORAGE_ERROR()); return; }
    const store = transaction.objectStore(DOCUMENTS_STORE);
    const fail = (error) => {
      failure = error?.code && typeof error.code === "string" ? error : STORAGE_ERROR();
      try { transaction.abort(); } catch { db.close(); reject(failure); }
    };
    const get = (key, callback) => {
      const request = store.get(key);
      request.onsuccess = () => {
        try { callback(request.result); } catch (error) { fail(error); }
      };
      return request;
    };
    transaction.oncomplete = () => { db.close(); resolve(result); };
    transaction.onabort = () => { db.close(); reject(failure ?? STORAGE_ERROR()); };
    transaction.onerror = () => { failure ??= STORAGE_ERROR(); };
    try { work({ store, get, setResult: (value) => { result = value; }, fail }); }
    catch (error) { fail(error); }
  });
}

function playCounts(saved, goals) {
  return goals.map((goal, index) => {
    const count = saved?.[index];
    return Number.isInteger(count) && count >= 0 && count <= goal ? count : 0;
  });
}

function resultFor(document, context = null, extra = {}) {
  return { document, context, revision: document.revision, effects: emptyEffects(), ...extra };
}

function defaultPublishChange() {
  if (typeof globalThis.BroadcastChannel !== "function") return;
  // Broadcast only an invalidation; persisted state is read again by each listener.
  try {
    const channel = new BroadcastChannel(CHANNEL_NAME);
    channel.postMessage({ changed: true });
    channel.close();
  } catch { /* Notification failure cannot roll back an already committed state. */ }
}

function defaultReadLegacy() {
  try {
    const values = LEGACY_KEYS.map((key) => globalThis.localStorage.getItem(key));
    return { rawState: values[0], rawFeedback: values[1], celebrationDay: values[2] };
  } catch {
    // Inaccessible v1 is not an empty device: never overwrite it via server restoration.
    throw STORAGE_ERROR();
  }
}

function defaultRandomHex() {
  return Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),
    (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function defaultSubscribeExternal(refresh) {
  let channel;
  if (typeof globalThis.BroadcastChannel === "function") {
    try { channel = new BroadcastChannel(CHANNEL_NAME); channel.onmessage = refresh; } catch { /* Focus fallback remains active. */ }
  }
  const visible = () => { if (globalThis.document?.visibilityState === "visible") void refresh(); };
  globalThis.addEventListener?.("focus", refresh);
  globalThis.document?.addEventListener("visibilitychange", visible);
  return () => {
    channel?.close();
    globalThis.removeEventListener?.("focus", refresh);
    globalThis.document?.removeEventListener("visibilitychange", visible);
  };
}

function migrationRecovery(legacy, document) {
  const issues = [];
  if (legacy.rawState !== null) {
    let raw;
    try { raw = typeof legacy.rawState === "string" ? JSON.parse(legacy.rawState) : legacy.rawState; }
    catch { issues.push("INVALID_LEGACY_JSON"); }
    if (raw && typeof raw === "object" && !Array.isArray(raw)) {
      // Report uncertain history without exposing original fields in UI/log diagnostics.
      if (!isValidDateKey(raw.lastStampedDate)) issues.push("INVALID_LEGACY_DATE");
      if (!Array.isArray(raw.stepsCompleted) || raw.stepsCompleted.length !== 4
        || raw.stepsCompleted.some((value) => typeof value !== "boolean")) issues.push("INVALID_LEGACY_PROGRESS");
      if (Object.keys(document.preferences).some((key) => Object.hasOwn(raw, key)
        && JSON.stringify(raw[key]) !== JSON.stringify(document.preferences[key]))) issues.push("LEGACY_PREFERENCES_NORMALIZED");
    } else if (!issues.length) issues.push("INVALID_LEGACY_STATE");
  }
  if (legacy.rawFeedback !== null && legacy.rawFeedback !== undefined) {
    let feedback;
    try { feedback = typeof legacy.rawFeedback === "string" ? JSON.parse(legacy.rawFeedback) : legacy.rawFeedback; }
    catch { issues.push("INVALID_LEGACY_FEEDBACK"); }
    if (!issues.includes("INVALID_LEGACY_FEEDBACK") && (!feedback || typeof feedback !== "object"
      || Array.isArray(feedback) || ["finalJingle", "reduceMotion"].some((key) =>
        Object.hasOwn(feedback, key) && typeof feedback[key] !== "boolean"))) issues.push("INVALID_LEGACY_FEEDBACK");
  }
  if (legacy.celebrationDay !== null && legacy.celebrationDay !== undefined
    && !isValidDateKey(legacy.celebrationDay)) issues.push("INVALID_LEGACY_CELEBRATION_DATE");
  return issues;
}

function validMeta(value) {
  if (value === null || typeof value === "boolean" || typeof value === "string") return true;
  if (typeof value === "number") return Number.isFinite(value);
  if (Array.isArray(value)) return value.every(validMeta);
  return value !== null && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype
    && Object.values(value).every(validMeta);
}

/** Transactional routine store over an injected synchronous-callback kv port. */
export function createRoutineStore({
  transact = defaultTransact,
  readLegacyStorage = defaultReadLegacy,
  publishChange = defaultPublishChange,
  subscribeExternal = defaultSubscribeExternal,
  now = () => new Date(),
  randomHex = defaultRandomHex,
} = {}) {
  function readLegacy(options) {
    if (Object.hasOwn(options, "legacy")) {
      const { rawState = null, rawFeedback = null, celebrationDay = null } = options.legacy;
      return { rawState, rawFeedback, celebrationDay };
    }
    return readLegacyStorage();
  }

  function readAfterSchoolPlay(day, goals) {
    return transact("readonly", ({ get, setResult }) => {
      get("after-school-play:" + day, (saved) => setResult(playCounts(saved, goals)));
    });
  }

  function advanceAfterSchoolPlay(day, goals, index, reset = false) {
    return transact("readwrite", ({ store, get, setResult }) => {
      const key = "after-school-play:" + day;
      get(key, (saved) => {
        const counts = playCounts(saved, goals);
        const previous = counts[index];
        counts[index] = reset ? 0 : Math.min(previous + 1, goals[index]);
        const changed = counts[index] !== previous;
        if (changed) store.put(counts, key);
        setResult({ counts, changed });
      });
    }, { durability: "strict" });
  }

  async function bootstrapDashboard(bootNow = now(), options = {}) {
    const dateKey = seoulDateKey(bootNow);
    let changed = false;
    const result = await transact("readwrite", ({ store, get, setResult }) => {
      get("state", (existing) => {
        if (existing !== undefined) {
          validateStateV2(existing);
          if (!Object.hasOwn(existing.days, dateKey)) {
            if (existing.revision === Number.MAX_SAFE_INTEGER) throw routineError("INVALID_STORED_STATE");
            existing.days[dateKey] = createDay();
            existing.revision += 1;
            store.put(existing, "state");
            changed = true;
          }
          get("migration-recovery", (recovery) => setResult(resultFor(existing, {
            dateKey, routineId: existing.days[dateKey].lastSelectedRoutineId,
          }, { bootstrapToken: null, recovery: recovery ?? [] })));
          return;
        }
        // Recheck state before inspecting v1. A valid v2 never reads or reimports v1.
        const legacy = readLegacy(options);
        const defaults = typeof options.legacyDefaults === "function" ? options.legacyDefaults(dateKey) : options.legacyDefaults;
        const document = migrateLegacyV1(legacy.rawState, legacy.rawFeedback, legacy.celebrationDay, dateKey, defaults);
        const recovery = migrationRecovery(legacy, document);
        const hasLegacy = Object.values(legacy).some((raw) => raw !== null && raw !== undefined);
        const token = hasLegacy ? null : randomHex();
        if (hasLegacy) store.put(structuredClone(legacy), "legacy-v1-backup");
        store.put(document, "state");
        store.put({ token, restoreEligible: !hasLegacy, dateKey }, "bootstrap-meta");
        store.put(recovery, "migration-recovery");
        changed = true;
        setResult(resultFor(document, { dateKey, routineId: "morning" }, { bootstrapToken: token, recovery }));
      });
    });
    if (changed) publishChange();
    return result;
  }

  async function readState() {
    return transact("readonly", ({ get, setResult }) => {
      get("state", (document) => {
        if (document === undefined) throw routineError("INVALID_STORED_STATE");
        setResult(validateStateV2(document));
      });
    });
  }

  async function commitCommand(command) {
    const result = await transact("readwrite", ({ store, get, setResult }) => {
      get("state", (document) => {
        const nextResult = reduceRoutineCommand(document, command, seoulDateKey(now()));
        if (document.revision === Number.MAX_SAFE_INTEGER) throw routineError("INVALID_COMMAND");
        nextResult.document.revision = document.revision + 1;
        nextResult.revision = nextResult.document.revision;
        const save = () => { store.put(nextResult.document, "state"); setResult(nextResult); };
        if (command.type === "updatePreferences" && !Object.hasOwn(document, "afterSchoolSettings")) {
          // Backup, first settings split, and requested edit commit/abort together.
          get("pre-r5-state-backup", (backup) => {
            if (backup === undefined) store.put(document, "pre-r5-state-backup");
            save();
          });
        } else save();
      });
    });
    publishChange();
    return result;
  }

  async function restoreInitialState(token, remoteDocument) {
    validateStateV2(remoteDocument);
    let changed = false;
    const result = await transact("readwrite", ({ store, get, setResult }) => {
      get("state", (current) => {
        validateStateV2(current);
        get("bootstrap-meta", (meta) => {
          if (typeof token !== "string" || !meta?.restoreEligible || token !== meta.token || current.revision !== 0) {
            setResult(resultFor(current, null, { restored: false }));
            return;
          }
          const restored = structuredClone(remoteDocument);
          restored.revision = current.revision + 1;
          restored.days[meta.dateKey] ??= createDay();
          validateStateV2(restored);
          store.put(restored, "state");
          store.put({ ...meta, restoreEligible: false, token: null }, "bootstrap-meta");
          changed = true;
          setResult(resultFor(restored, {
            dateKey: meta.dateKey, routineId: restored.days[meta.dateKey].lastSelectedRoutineId,
          }, { restored: true }));
        });
      });
    });
    if (changed) publishChange();
    return result;
  }

  async function readMirrorMeta() {
    return transact("readonly", ({ get, setResult }) => {
      get("mirror-meta", (meta) => setResult(meta ?? null));
    });
  }

  async function writeMirrorMeta(metaOrUpdater) {
    return transact("readwrite", ({ store, get, setResult }) => {
      get("mirror-meta", (previous) => {
        const meta = typeof metaOrUpdater === "function" ? metaOrUpdater(previous ?? null) : metaOrUpdater;
        let valid = false;
        try { valid = validMeta(meta); } catch { /* Cycles and non-JSON metadata are invalid. */ }
        if (!valid || meta === null || Array.isArray(meta) || typeof meta !== "object") throw routineError("INVALID_COMMAND");
        store.put(structuredClone(meta), "mirror-meta");
        setResult(structuredClone(meta));
      });
    });
  }

  function subscribeToState(onChange) {
    if (typeof onChange !== "function") throw routineError("INVALID_COMMAND");
    let active = true;
    let lastRevision = -1;
    const notify = (change) => {
      if (!active) return;
      try { onChange(change); } catch { /* A caller's rendering error is not a storage failure. */ }
    };
    const refresh = async () => {
      try {
        const document = await readState();
        if (!active || document.revision <= lastRevision) return;
        lastRevision = document.revision;
        notify({ document, revision: document.revision, effects: emptyEffects(), source: "external" });
      } catch (error) {
        notify({ error, effects: emptyEffects(), source: "external" });
      }
    };
    const stopExternal = subscribeExternal(refresh);
    return () => {
      active = false;
      stopExternal?.();
    };
  }

  return {
    readAfterSchoolPlay,
    advanceAfterSchoolPlay,
    bootstrapDashboard,
    readState,
    commitCommand,
    restoreInitialState,
    readMirrorMeta,
    writeMirrorMeta,
    subscribeToState,
  };
}

const defaultStore = createRoutineStore();
export const {
  readAfterSchoolPlay,
  advanceAfterSchoolPlay,
  bootstrapDashboard,
  readState,
  commitCommand,
  restoreInitialState,
  readMirrorMeta,
  writeMirrorMeta,
  subscribeToState,
} = defaultStore;
