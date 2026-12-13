/** Explicit routine scopes keep legacy morning storage and after-school Blobs apart. */
import {
  SUPPORTED_THEMES, STEP_IDS, buildMediaRecordId, classifyMediaPath,
  clearMediaBySlot, clearMediaByTheme, getImageMimeType, loadMediaPoolByTheme,
  normalizeRelPath, extractDisplayName, parseZipEntries, pickRandomFromPool, putMediaItems,
  MAX_ZIP_ENTRY_BYTES, matchNumberblocksThemes, CARBOT_THEME_RE,
} from "./media_store.js?release=v43";
import { AFTER_SCHOOL_STEP_IDS } from "./routines.js?release=v43";
import { THEMES } from "./assets.js?release=v43";

export { AFTER_SCHOOL_STEP_IDS };

export const ROUTINE_MEDIA_DB_NAME = "family_dashboard_media_v2";
export const ROUTINE_MEDIA_STORE = "mediaPool";
export const IMPORT_BATCH_MAX_BYTES = 16 * 1024 * 1024;
export const IMPORT_BATCH_MAX_ITEMS = 4;

export function routineStepIds(routineId) {
  if (routineId === "morning") return STEP_IDS;
  if (routineId === "after_school") return AFTER_SCHOOL_STEP_IDS;
  throw new TypeError("알 수 없는 루틴입니다.");
}

export function validateMediaScope({ routineId, themeId, stepId }, requireStep = false) {
  const steps = routineStepIds(routineId);
  if (!SUPPORTED_THEMES.includes(themeId)) throw new TypeError("알 수 없는 테마입니다.");
  if ((requireStep || stepId !== undefined) && !steps.includes(stepId)) throw new TypeError("알 수 없는 행동입니다.");
  return steps;
}

export function buildRoutineMediaRecordId({ routineId, themeId, stepId, relPath }) {
  validateMediaScope({ routineId, themeId, stepId }, true);
  const path = normalizeRelPath(relPath);
  if (!path || /(^|\/)\.\.(\/|$)/.test(path)) throw new TypeError("잘못된 파일 경로입니다.");
  const legacyId = buildMediaRecordId(themeId, stepId, path);
  return routineId === "morning" ? legacyId : `${routineId}:${legacyId}`;
}

/** Ambiguous archive names are unclassified; explicit per-slot uploads need no guessing. */
export function classifyRoutineMediaPath(path, { routineId, themeId }) {
  validateMediaScope({ routineId, themeId });
  const relPath = normalizeRelPath(path);
  if (!relPath || /(^|\/)(?:\.|__MACOSX(?:\/|$))|(^|\/)posters?\//i.test(relPath)) return null;
  const mimeType = getImageMimeType(relPath);
  if (!mimeType) return null;
  if (routineId === "morning") return classifyMediaPath(relPath, themeId);
  const aliases = {
    shoes_away: /(?:^|[\/_. -])shoes?(?:_away)?(?=$|[\/_. -])|신발/iu,
    outerwear_away: /(?:^|[\/_. -])(?:outerwear(?:_away)?|coat)(?=$|[\/_. -])|겉옷/iu,
    bag_away: /(?:^|[\/_. -])bag(?:_away)?(?=$|[\/_. -])|가방/iu,
    wash_hands: /(?:^|[\/_. -])(?:wash_hands|handwash|hands)(?=$|[\/_. -])|손\s*씻/iu,
  };
  const matches = AFTER_SCHOOL_STEP_IDS.filter((step) => aliases[step].test(relPath));
  const themeNames = {
    babyshark: /아기상어|(?:아빠|엄마|할머니|할아버지)상어|shark/i,
    pororo: /뽀로로|pororo|crong|eddy|loopy|petty/i,
    tayo: /타요|로기|라니|가니|(?:^|[\/_. -])(?:tayo|rogi|lani|gani)(?=$|[\/_. -])/i,
    carbot: CARBOT_THEME_RE,
  };
  const themes = ["babyshark", "pororo", "tayo", "carbot"].filter((theme) => themeNames[theme].test(relPath));
  const nb = matchNumberblocksThemes(relPath);
  if (nb.is610) themes.push("numberblocks610");
  if (nb.is15) themes.push("numberblocks");
  else if (nb.isGeneric) themes.push(themeId === "numberblocks610" ? "numberblocks610" : "numberblocks");
  if (matches.length !== 1 || themes.length > 1) return null;
  return { theme: themes[0] || themeId, step: matches[0], relPath,
    displayName: extractDisplayName(relPath), mimeType };
}

export function openRoutineMediaDb() {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("IndexedDB를 지원하지 않는 환경입니다."));
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(ROUTINE_MEDIA_DB_NAME, 1);
    let blocked = false;
    request.onupgradeneeded = () => {
      const store = request.result.createObjectStore(ROUTINE_MEDIA_STORE, { keyPath: "id" });
      store.createIndex("byRoutineThemeStep", ["routineId", "theme", "step"], { unique: false });
    };
    request.onsuccess = () => {
      if (blocked) { request.result.close(); return; }
      request.result.onversionchange = () => request.result.close();
      resolve(request.result);
    };
    request.onerror = () => reject(request.error || new Error("미디어 저장소를 열지 못했습니다."));
    request.onblocked = () => {
      blocked = true;
      reject(new Error("다른 탭에서 미디어 저장소를 사용하고 있습니다."));
    };
  });
}

async function transaction(mode, apply) {
  const db = await openRoutineMediaDb();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(ROUTINE_MEDIA_STORE, mode);
      let result;
      tx.oncomplete = () => resolve(result);
      tx.onerror = tx.onabort = () => reject(tx.error || new Error("미디어 저장에 실패했습니다."));
      try { apply(tx.objectStore(ROUTINE_MEDIA_STORE), (value) => { result = value; }); }
      catch (error) { tx.abort(); reject(error); }
    });
  } finally { db.close(); }
}

export async function loadRoutineMedia(scope) {
  const steps = validateMediaScope(scope);
  if (scope.routineId === "morning") return (await loadMediaPoolByTheme(scope.themeId))[scope.themeId];
  const buckets = Object.fromEntries(steps.map((step) => [step, []]));
  if (typeof indexedDB === "undefined") return buckets;
  const records = await transaction("readonly", (store, done) => {
    const prefix = [scope.routineId, scope.themeId];
    const request = store.index("byRoutineThemeStep").getAll(IDBKeyRange.bound(prefix, [...prefix, []]));
    request.onsuccess = () => done(request.result);
  });
  for (const item of records) {
    if (item.routineId === scope.routineId && item.theme === scope.themeId && steps.includes(item.step)
      && item.id === buildRoutineMediaRecordId({ ...scope, stepId: item.step, relPath: item.relPath })) buckets[item.step].push(item);
  }
  return buckets;
}

export async function putRoutineMedia({ routineId, themeId, stepId, items }) {
  validateMediaScope({ routineId, themeId, stepId }, true);
  if (!Array.isArray(items)) throw new TypeError("미디어 목록이 필요합니다.");
  const records = items.map((item) => {
    for (const [field, expected] of [["routineId", routineId], ["theme", themeId], ["step", stepId]]) {
      if (item[field] !== undefined && item[field] !== expected) throw new TypeError("미디어 범위가 일치하지 않습니다.");
    }
    const relPath = normalizeRelPath(item.relPath || item.name);
    const mimeType = getImageMimeType(relPath);
    if (!mimeType || !(item.blob instanceof Blob) || item.blob.size === 0 || item.blob.size > MAX_ZIP_ENTRY_BYTES
      || (item.blob.type && item.blob.type !== mimeType)) throw new TypeError("지원하지 않는 이미지입니다(최대 50MB).");
    const id = buildRoutineMediaRecordId({ routineId, themeId, stepId, relPath });
    if (item.id !== undefined && item.id !== id) throw new TypeError("미디어 ID가 범위와 일치하지 않습니다.");
    return { id, routineId, theme: themeId, step: stepId, relPath,
      displayName: extractDisplayName(relPath), mimeType, size: item.blob.size,
      blob: item.blob, addedAt: item.addedAt ?? Date.now() };
  });
  if (!records.length) return 0;
  if (routineId === "morning") return putMediaItems(records);
  return transaction("readwrite", (store, done) => {
    records.forEach((record) => store.put(record));
    done(records.length);
  });
}

export async function clearRoutineMedia(scope) {
  validateMediaScope(scope);
  const { routineId, themeId, stepId } = scope;
  if (routineId === "morning") return stepId === undefined ? clearMediaByTheme(themeId) : clearMediaBySlot(themeId, stepId);
  return transaction("readwrite", (store) => {
    const index = store.index("byRoutineThemeStep");
    const prefix = [routineId, themeId];
    const range = stepId === undefined ? IDBKeyRange.bound(prefix, [...prefix, []])
      : IDBKeyRange.only([...prefix, stepId]);
    const request = index.openCursor(range);
    request.onsuccess = () => {
      const cursor = request.result;
      if (!cursor) return;
      const record = cursor.value;
      if (record.routineId === routineId && record.theme === themeId && (stepId === undefined || record.step === stepId)) cursor.delete();
      cursor.continue();
    };
  });
}

export function selectRoutineMedia({ routineId, themeId, pool, previous = {}, rng = Math.random }) {
  return Object.fromEntries(validateMediaScope({ routineId, themeId }).map((stepId) => [stepId,
    pickRandomFromPool(pool[stepId] || [], rng, previous[stepId])?.id || null]));
}

/** Pure resolution. The caller owns pool object URLs and revokes them after rendering. */
export function resolveRoutineStepMedia({ document, routineId, themeId, stepId, pool = [], selectedId, defaultUrl = null, createObjectURL = (blob) => URL.createObjectURL(blob) }) {
  validateMediaScope({ routineId, themeId, stepId }, true);
  const themeFixed = routineId === "after_school" ? document.afterSchoolImagesByTheme?.[themeId]?.[stepId] : null;
  const commonFixed = routineId === "after_school" ? document.afterSchoolImages?.[stepId] : document.preferences?.customImages?.[stepId];
  const fixed = themeFixed || commonFixed;
  const selected = pool.find((item) => item.id === selectedId && item.theme === themeId && item.step === stepId
    && (routineId === "morning" ? !item.routineId || item.routineId === "morning" : item.routineId === routineId));
  if (selected && (THEMES[themeId]?.preferThemeMedia || !fixed)) {
    return { url: createObjectURL(selected.blob), source: "pool", recordId: selected.id };
  }
  if (fixed) return { url: fixed, source: themeFixed ? "theme-fixed" : "common-fixed", recordId: null };
  return { url: defaultUrl, source: "default", recordId: null };
}

export async function importRoutineMedia({
  routineId,
  themeId,
  stepId,
  files,
  batchMaxBytes = IMPORT_BATCH_MAX_BYTES,
  batchMaxItems = IMPORT_BATCH_MAX_ITEMS,
  onProgress = null,
}) {
  validateMediaScope({ routineId, themeId, stepId });
  if (!Number.isSafeInteger(batchMaxBytes) || batchMaxBytes <= 0
    || !Number.isSafeInteger(batchMaxItems) || batchMaxItems <= 0) throw new TypeError("잘못된 가져오기 배치 크기입니다.");
  let saved = 0;
  let unclassified = 0;
  const byTheme = Object.fromEntries(SUPPORTED_THEMES.map((theme) => [theme, 0]));
  const groups = new Map();
  let bufferedItems = 0;
  let bufferedBytes = 0;

  const classify = (path) => {
    const relPath = normalizeRelPath(path);
    const meta = stepId
      ? { theme: themeId, step: stepId, relPath, mimeType: getImageMimeType(relPath) }
      : classifyRoutineMediaPath(relPath, { routineId, themeId });
    return meta?.mimeType ? meta : null;
  };

  const flush = async () => {
    if (!groups.size) return;
    const pendingGroups = [...groups.values()];
    groups.clear();
    bufferedItems = 0;
    bufferedBytes = 0;
    for (const group of pendingGroups) {
      const count = await putRoutineMedia(group);
      saved += count;
      byTheme[group.themeId] += count;
    }
    onProgress?.({ saved, unclassified });
  };

  const add = async (meta, blob) => {
    if (!(blob instanceof Blob) || blob.size === 0 || blob.size > MAX_ZIP_ENTRY_BYTES
      || (blob.type && blob.type !== meta.mimeType)) throw new TypeError("지원하지 않는 이미지입니다(최대 50MB).");
    const image = new Image();
    const url = URL.createObjectURL(blob);
    try { image.src = url; await image.decode(); }
    catch { throw new TypeError("이미지 디코딩에 실패했습니다."); }
    finally { image.removeAttribute("src"); URL.revokeObjectURL(url); }
    // Flush before the next file would overflow the current bounded batch.
    if (bufferedItems && bufferedBytes + blob.size > batchMaxBytes) await flush();
    const key = `${meta.theme}:${meta.step}`;
    if (!groups.has(key)) groups.set(key, { routineId, themeId: meta.theme, stepId: meta.step, items: [] });
    groups.get(key).items.push({ relPath: meta.relPath, blob });
    bufferedItems += 1;
    bufferedBytes += blob.size || 0;
    if (bufferedItems >= batchMaxItems || bufferedBytes >= batchMaxBytes) {
      await flush();
    }
  };

  try { for (const file of files) {
    if (/\.zip$/i.test(file.name)) {
      let currentMeta = null;
      const shouldReadEntry = (entryPath) => {
        const meta = classify(entryPath);
        if (!meta) {
          unclassified += 1;
          return false;
        }
        currentMeta = meta;
        return true;
      };
      for await (const entry of parseZipEntries(file, { shouldReadEntry })) {
        const meta = currentMeta;
        currentMeta = null;
        await add(meta, new Blob([entry.bytes], { type: meta.mimeType }));
      }
    } else {
      const meta = classify(file.webkitRelativePath || file.name);
      if (!meta) {
        unclassified += 1;
        continue;
      }
      await add(meta, file);
    }
  }
  await flush();
  } catch (error) {
    error.importResult = { saved, unclassified, byTheme: { ...byTheme } };
    throw error;
  }
  return { saved, unclassified, byTheme };
}
