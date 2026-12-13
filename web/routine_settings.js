import { getRoutine } from "./routines.js?release=v43";
import { resolveUploadedImageMime, MAX_ZIP_ENTRY_BYTES } from "./media_store.js?release=v43";
import * as assets from "./assets.js?release=v43";
import { getRoutineSettings, seoulDateKey, storedImageUrl } from "./routine_state.js?release=v43";
import { afterSchoolArt } from "./after_school_view.js?release=v43";
import {
  loadRoutineMedia, clearRoutineMedia, importRoutineMedia, routineStepIds,
  selectRoutineMedia, resolveRoutineStepMedia,
} from "./routine_media.js?release=v43";

const SOURCE_LABEL = { "theme-fixed": "테마 고정 그림", "common-fixed": "공통 고정 그림", pool: "모음", default: "기본 내장 그림" };
const ERROR_MESSAGE = {
  REVISION_CONFLICT: "진행을 새로 불러왔어요. 다시 눌러 주세요.",
  STORAGE_WRITE_FAILED: "저장하지 못했어요. 한 번 더 눌러 주세요.",
  INVALID_STORED_STATE: "저장 자료를 확인할 수 없습니다. 복구가 필요합니다.",
};

export async function readRoutineFixedImage(file, slot, dom = globalThis.document) {
  const mime = resolveUploadedImageMime(file);
  if (!/^image\/(png|jpeg|gif|webp|svg\+xml)$/.test(mime)) throw new Error("PNG·JPG·GIF·WebP·SVG 이미지를 선택해 주세요.");
  if (slot.startsWith("mascot") && (mime === "image/svg+xml" || /\.svgz?$/i.test(file.name))) {
    throw new Error("마스코트는 기본 그림을 사용하거나 PNG·JPG·GIF·WebP로 등록해 주세요.");
  }
  if (!file.size || file.size > MAX_ZIP_ENTRY_BYTES) throw new Error("이미지는 0바이트 초과, 50MB 이하여야 합니다.");
  if (["image/gif", "image/webp", "image/svg+xml"].includes(mime) && file.size > 900_000) {
    throw new Error("900KB 초과 이미지는 행동 그림 모음에 추가해 주세요.");
  }
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).replace(/^data:[^;,]*/, `data:${mime}`));
    reader.onerror = reader.onabort = () => reject(new Error("이미지 파일을 읽을 수 없습니다."));
    reader.readAsDataURL(file);
  });
  const image = await new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("이미지 디코딩에 실패했습니다."));
    img.src = url;
  });
  if (["image/gif", "image/webp", "image/svg+xml"].includes(mime)) return url;
  if (mime === "image/png" && Math.max(image.width, image.height) <= 512 && file.size <= 900_000) return url;
  const scale = Math.min(1, 512 / Math.max(image.width, image.height));
  const canvas = dom.createElement("canvas");
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL(mime === "image/png" ? "image/png" : "image/jpeg", 0.86);
}

/** Owns parent controls only. Child state, effects, gestures and dialog focus remain with app.js. */
export function createRoutineSettings({
  getDocument, getContext, commit, onClose = () => {}, onMediaChange = () => {},
  onPreviewSound = () => {}, onRetryMirror = async () => {}, getMirrorStatus = () => null,
  now = () => new Date(), dom = globalThis.document,
  media = { loadRoutineMedia, clearRoutineMedia, importRoutineMedia, selectRoutineMedia },
  readFixedImage = readRoutineFixedImage,
}) {
  if (![getDocument, getContext, commit].every((fn) => typeof fn === "function")) throw new TypeError("설정 상태와 커밋 함수가 필요합니다.");
  const byId = (id) => dom.getElementById(id);
  const dialog = byId("parent-dialog");
  const fields = byId("routine-editor-fields");
  const primary = byId("routine-primary-settings");
  primary.append(byId("routine-child-name-field"), byId("routine-feedback-toggles"));
  const records = byId("routine-record-actions");
  records.querySelector(".btn-row").prepend(byId("coat-actions"));
  fields.insertBefore(byId("routine-morning-settings"), records);
  fields.append(byId("routine-extra-feedback"), byId("routine-device-settings"));
  byId("routine-device-settings").append(byId("routine-location-field"), byId("shell-release"));
  const body = dialog.querySelector(".dialog-body");
  body.append(byId("supplies-details"));
  const tabs = [...dialog.querySelectorAll("[data-editor-routine]")];
  let editorRoutineId = getContext().routineId;
  let generation = 0;
  let mediaRenderTicket = 0;
  let pending = Promise.resolve(true);
  let statusVersion = 0;
  let activeOperation = 0;
  let errorVersion = 0;
  let activeErrorVersion = 0;
  let saveError = null;
  let confirming = false;
  let destroyed = false;
  const listeners = [];
  const urls = new Set();
  const fileReads = new Set();
  const ownRevisions = new Map();
  const fieldTickets = new Map();
  let fieldTicket = 0;

  const listen = (node, type, listener) => {
    node.addEventListener(type, listener);
    listeners.push(() => node.removeEventListener(type, listener));
  };
  const note = (message, id = "save-status-note") => { byId(id).textContent = message; };
  function getEditorContext() {
    const child = getContext();
    return { routineId: editorRoutineId, dateKey: child.routineId === editorRoutineId ? child.dateKey : seoulDateKey(now()) };
  }
  const progressSignature = (document, target) => {
    const run = document.days?.[target.dateKey]?.[target.routineId];
    return JSON.stringify({ steps: Object.fromEntries(routineStepIds(target.routineId).map((id) => [id, run?.steps?.[id] ?? "pending"])),
      doneOrder: run?.doneOrder ?? [], finaleClaimed: run?.finaleClaimed ?? false });
  };
  const capture = () => {
    const document = getDocument();
    const context = getEditorContext();
    return { ...context, themeId: getRoutineSettings(document, editorRoutineId).theme,
      expectedRevision: document.revision, generation, progressBaseline: progressSignature(document, context),
      selectionBaseline: JSON.stringify(document.days?.[context.dateKey]?.[context.routineId]?.mediaSelectionByTheme ?? {}) };
  };
  const isVisible = (target) => !destroyed && target.generation === generation;
  const command = (target, type, payload) => ({ context: { dateKey: target.dateKey, routineId: target.routineId },
    expectedRevision: target.expectedRevision, type, payload });
  const updatePayload = (patch = {}) => ({ preferencesPatch: {}, feedbackPatch: {}, afterSchoolImagesPatch: {}, ...patch });

  function enqueue(work) {
    const operation = ++statusVersion;
    const observedErrorVersion = errorVersion;
    pending = pending.then(async (previousSuccess) => {
      if (destroyed) return false;
      activeOperation = operation;
      activeErrorVersion = observedErrorVersion;
      try { await work(previousSuccess); return true; }
      catch (error) {
        saveError = error;
        errorVersion += 1;
        note(ERROR_MESSAGE[error.code] || error.message || ERROR_MESSAGE.STORAGE_WRITE_FAILED);
        return false;
      }
    });
    return pending;
  }

  async function send(target, type, payload) {
    const operation = activeOperation;
    let revision = target.expectedRevision;
    const document = getDocument();
    const observedRevision = document.revision;
    if (revision < observedRevision) {
      let ownedRevision = revision;
      while (ownedRevision < observedRevision && ownRevisions.has(ownedRevision)) ownedRevision = ownRevisions.get(ownedRevision);
      const sameTheme = getRoutineSettings(document, target.routineId).theme === target.themeId;
      const sameTarget = type === "updatePreferences" || type === "selectRoutine" ? sameTheme
        : type === "setMediaSelection" ? sameTheme && target.selectionBaseline === JSON.stringify(document.days?.[target.dateKey]?.[target.routineId]?.mediaSelectionByTheme ?? {})
          : sameTheme && target.progressBaseline === progressSignature(document, target);
      // Advance only a complete chain of this editor's commits, with the original target intact.
      // A missing edge belongs to another writer; retain the original revision for rejection.
      if (ownedRevision === observedRevision && sameTarget) revision = ownedRevision;
    }
    let result;
    try { result = await commit(command({ ...target, expectedRevision: revision }, type, payload)); }
    catch (error) { error.commandType = type; throw error; }
    if (result?.ok === false || result?.error) {
      const error = new Error(result.error?.message || ERROR_MESSAGE.STORAGE_WRITE_FAILED);
      error.code = result.error?.code || result.code;
      error.commandType = type;
      throw error;
    }
    if (result?.document?.revision === revision + 1) ownRevisions.set(revision, result.document.revision);
    if (activeErrorVersion === errorVersion) saveError = null;
    if (!saveError && isVisible(target) && operation === statusVersion) note(`${getRoutine(target.routineId).label} 설정을 저장했습니다.`);
    return result;
  }

  function appendButton(parent, label, callback, data = {}) {
    const button = dom.createElement("button");
    button.type = "button";
    button.className = "clear-img-btn";
    button.textContent = label;
    Object.assign(button.dataset, data);
    button.addEventListener("click", callback);
    parent.append(button);
    return button;
  }

  function upload(parent, label, data, handler, multiple = false, accept = "image/*") {
    const wrapper = dom.createElement("label");
    wrapper.className = "upload-file-label";
    wrapper.append(label);
    const input = dom.createElement("input");
    input.type = "file";
    input.multiple = multiple;
    input.accept = accept;
    Object.assign(input.dataset, data);
    input.addEventListener("change", (event) => {
      const files = [...(event.target.files || [])];
      event.target.value = "";
      if (files.length) handler(files);
    });
    wrapper.append(input);
    parent.append(wrapper);
    return input;
  }

  function releaseUrls() { for (const url of urls) URL.revokeObjectURL(url); urls.clear(); }

  function defaultImage(routineId, stepId) {
    const art = routineId === "morning" ? assets.STEP_ILLUSTRATIONS?.[stepId]
      : afterSchoolArt(stepId);
    const style = dom.defaultView?.getComputedStyle(dialog);
    const themed = art?.replace(/var\((--[\w-]+)\)/g, (_, name) => style?.getPropertyValue(name).trim() || "Canvas");
    return themed ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(themed)}` : null;
  }

  function preview(parent, resolved, title) {
    const url = resolved.source === "pool" && urls.has(resolved.url) ? resolved.url : storedImageUrl(resolved.url);
    if (url) {
      const image = dom.createElement("img");
      image.className = "routine-image-preview";
      image.alt = `${title} 미리보기`;
      const reduceMotion = getRoutineSettings(getDocument(), editorRoutineId).feedback?.reduceMotion
        || dom.defaultView?.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      if (reduceMotion) image.onload = () => {
        if (!image.isConnected) return;
        const still = dom.createElement("canvas");
        still.className = image.className;
        const scale = Math.min(1, 512 / Math.max(image.naturalWidth, image.naturalHeight, 1));
        still.width = Math.max(1, Math.round(image.naturalWidth * scale));
        still.height = Math.max(1, Math.round(image.naturalHeight * scale));
        still.setAttribute("role", "img");
        still.setAttribute("aria-label", image.alt);
        try { still.getContext("2d").drawImage(image, 0, 0, still.width, still.height); image.replaceWith(still); }
        catch { image.hidden = true; }
      };
      image.src = url;
      parent.append(image);
    }
    const source = dom.createElement("p");
    source.className = "status-note";
    source.dataset.mediaSource = resolved.source;
    source.textContent = `표시 출처: ${SOURCE_LABEL[resolved.source]}`;
    parent.append(source);
  }

  async function refreshMedia(target) {
    const ticket = ++mediaRenderTicket;
    const pool = await media.loadRoutineMedia(target);
    if (!isVisible(target) || ticket !== mediaRenderTicket) return;
    releaseUrls();
    const document = getDocument();
    const safeImages = (images) => Object.fromEntries(Object.entries(images || {}).map(([key, value]) => [key, storedImageUrl(value)]));
    const displayDocument = { ...document,
      preferences: { ...document.preferences, customImages: safeImages(document.preferences?.customImages) },
      afterSchoolImages: safeImages(document.afterSchoolImages),
      afterSchoolImagesByTheme: { [target.themeId]: safeImages(document.afterSchoolImagesByTheme?.[target.themeId]) } };
    const settings = getRoutineSettings(document, target.routineId);
    const run = document.days?.[target.dateKey]?.[target.routineId];
    const grid = byId("media-pool-grid");
    const fixedGrid = byId("custom-image-grid");
    const otherGrid = byId("other-theme-custom-grid");
    grid.replaceChildren();
    fixedGrid.replaceChildren();
    otherGrid?.replaceChildren();
    const steps = getRoutine(target.routineId).steps;
    for (const step of steps) {
      const records = pool[step.id] || [];
      const selectedId = run?.mediaSelectionByTheme?.[target.themeId]?.[step.id];
      const resolved = resolveRoutineStepMedia({ document: displayDocument, ...target, stepId: step.id, pool: records, selectedId,
        defaultUrl: defaultImage(target.routineId, step.id), createObjectURL: (blob) => {
          const url = URL.createObjectURL(blob); urls.add(url); return url;
        } });
      const card = dom.createElement("div");
      card.className = "media-pool-card routine-step-tile";
      card.dataset.customCard = step.id;
      const head = dom.createElement("div");
      head.className = "media-pool-card-head";
      const title = dom.createElement("h4");
      title.className = "image-slot-title";
      title.textContent = `${step.title} · `;
      const count = dom.createElement("span");
      count.className = "media-pool-count";
      count.textContent = `${records.length}개`;
      title.append(count);
      head.append(title);
      card.append(head);
      preview(card, resolved, step.title);
      const fixed = target.routineId === "after_school" ? document.afterSchoolImagesByTheme?.[target.themeId]?.[step.id]
        : settings.customImages?.[step.id];
      fixedCard(step.id, step.title, fixed, null, true, card);
      const poolActions = dom.createElement("div");
      poolActions.className = "image-slot-actions routine-collection-actions";
      card.append(poolActions);
      upload(poolActions, "모음 추가", { poolStep: step.id }, (files) => {
        const original = { ...target, expectedRevision: getDocument().revision, stepId: step.id };
        enqueue(() => importFiles(original, files));
      }, true, ".zip,application/zip,application/x-zip-compressed,.png,image/png,.gif,image/gif");
      appendButton(poolActions, "비우기", () => {
        const original = { ...target, expectedRevision: getDocument().revision, stepId: step.id };
        enqueue(async () => {
          await media.clearRoutineMedia(original);
          await updateSelection(original);
          await onMediaChange(original, { reason: "clear-slot" });
          if (isVisible(original)) { await render(); note("해당 행동 모음을 비웠습니다.", "media-pool-status"); }
        });
      }, { clearPoolStep: step.id }).disabled = !records.length;
      grid.append(card);
    }
    const activeKeys = [`mascot_${target.themeId}`, `stamp_${target.themeId}`];
    const allCustomKeys = ["mascot", ...Object.keys(assets.THEMES).map((theme) => `mascot_${theme}`), "stamp", ...Object.keys(assets.THEMES).map((theme) => `stamp_${theme}`)];
    for (const key of activeKeys) {
      const sep = key.indexOf("_");
      const kind = key.slice(0, sep);
      const theme = key.slice(sep + 1);
      const label = `${assets.THEMES[theme].badge} ${kind === "mascot" ? "마스코트" : "도장"}`;
      fixedCard(key, label, settings.customImages?.[key], null, false, fixedGrid);
    }
    const otherKeys = allCustomKeys.filter((key) => !activeKeys.includes(key));
    for (const key of otherKeys) {
      const sep = key.indexOf("_");
      const kind = sep < 0 ? key : key.slice(0, sep);
      const theme = sep < 0 ? "" : key.slice(sep + 1);
      const label = `${theme ? assets.THEMES[theme].badge : "공통"} ${kind === "mascot" ? "마스코트" : "도장"}`;
      fixedCard(key, label, settings.customImages?.[key], null, false, otherGrid || fixedGrid);
    }

    function fixedCard(key, label, value, resolved, actionImage, parent = fixedGrid) {
      const inTile = parent !== fixedGrid && parent !== otherGrid;
      const card = dom.createElement("div");
      card.className = "image-slot-card";
      if (!inTile) {
        card.dataset.customCard = key;
        const title = dom.createElement("h4");
        title.className = "image-slot-title";
        title.textContent = `${label} (${value ? "등록됨" : "기본"})`;
        card.append(title);
      } else {
        card.classList.add("routine-tile-fixed");
      }
      if (resolved) preview(card, resolved, label);
      const actions = inTile ? card : dom.createElement("div");
      if (!inTile) {
        actions.className = "image-slot-actions";
        card.append(actions);
      }
      upload(actions, inTile ? "PNG 고정" : "PNG 등록", { customSlot: key }, (files) => {
        const original = { ...target, expectedRevision: getDocument().revision, stepId: key };
        // File decoding must not block tab/theme edits. Merge only the original unchanged slot.
        const before = fixedValue(getDocument(), original, actionImage);
        const reading = readFixedImage(files[0], key, dom).then((image) => enqueue(async () => {
          if (fixedValue(getDocument(), original, actionImage) !== before) {
            throw Object.assign(new Error(ERROR_MESSAGE.REVISION_CONFLICT), { code: "REVISION_CONFLICT" });
          }
          await writeFixed({ ...original, expectedRevision: getDocument().revision }, image, actionImage);
        }), (error) => enqueue(() => { throw error; }));
        fileReads.add(reading);
        reading.finally(() => fileReads.delete(reading));
      }, false, ".png,image/png");
      appendButton(actions, inTile ? "해제" : "초기화", () => {
        const original = { ...target, expectedRevision: getDocument().revision, stepId: key };
        enqueue(() => writeFixed(original, null, actionImage));
      }, { resetCustomSlot: key }).disabled = !value;
      parent.append(card);
    }
  }

  function fixedValue(document, target, actionImage) {
    return actionImage && target.routineId === "after_school"
      ? document.afterSchoolImagesByTheme?.[target.themeId]?.[target.stepId] ?? null
      : getRoutineSettings(document, target.routineId).customImages?.[target.stepId] ?? null;
  }

  async function writeFixed(target, value, actionImage) {
    const patch = actionImage && target.routineId === "after_school"
      ? { afterSchoolThemeImagePatch: { themeId: target.themeId, stepId: target.stepId, value } }
      : { preferencesPatch: { customImages: { [target.stepId]: value } } };
    await send(target, "updatePreferences", updatePayload(patch));
    await onMediaChange(target, { reason: "fixed-image" });
    if (isVisible(target)) await render();
  }

  async function updateSelection(target, reroll = false) {
    const pool = await media.loadRoutineMedia(target);
    const previous = getDocument().days?.[target.dateKey]?.[target.routineId]?.mediaSelectionByTheme?.[target.themeId] || {};
    const selection = media.selectRoutineMedia({ ...target, pool, previous: reroll ? previous : {} });
    if (!reroll) for (const stepId of routineStepIds(target.routineId)) {
      if (pool[stepId]?.some((item) => item.id === previous[stepId])) selection[stepId] = previous[stepId];
    }
    if (reroll || Object.entries(selection).some(([stepId, id]) => (previous[stepId] ?? null) !== id)) {
      await send(target, "setMediaSelection", { themeId: target.themeId, selection });
    }
  }

  async function importFiles(target, files) {
    if (isVisible(target)) note("파일을 확인하고 저장하는 중...", "media-pool-status");
    let failure;
    let result;
    try { result = await media.importRoutineMedia({
      ...target,
      files,
      onProgress: ({ saved }) => {
        if (isVisible(target)) note(`저장 중... ${saved}개 완료`, "media-pool-status");
      },
    }); } catch (error) {
      if (!error.importResult) throw error;
      failure = error;
      result = error.importResult;
    }
    const themes = Object.keys(result.byTheme || {}).filter((themeId) => result.byTheme[themeId] > 0);
    for (const themeId of themes) {
      const imported = { ...target, themeId, expectedRevision: getDocument().revision };
      await updateSelection(imported);
      await onMediaChange(imported, { reason: "upload" });
    }
    if (isVisible(target)) {
      await render();
      note(`${result.saved}개 저장 · 미분류 ${result.unclassified}개${failure ? " · 가져오기 중단: 나머지 파일을 확인해 주세요." : ""}`, "media-pool-status");
      const summary = byId("media-upload-summary");
      summary.textContent = Object.keys(assets.THEMES).map((themeId) => `${assets.THEMES[themeId].name} ${result.byTheme?.[themeId] || 0}개`).join(" · ");
      summary.hidden = false;
    }
    if (failure) { failure.commandType = "importMedia"; throw failure; }
    if (saveError?.commandType === "importMedia" && activeErrorVersion === errorVersion) {
      saveError = null;
      if (isVisible(target)) note("그림을 저장했습니다.");
    }
  }

  async function render() {
    if (destroyed) return;
    const target = capture();
    const document = getDocument();
    const settings = getRoutineSettings(document, editorRoutineId);
    const feedback = settings.feedback || {};
    const run = document.days?.[target.dateKey]?.[target.routineId];
    const modeLabel = getRoutine(editorRoutineId).label;
    dialog.dataset.theme = settings.theme;
    dialog.dataset.editorRoutineId = editorRoutineId;
    byId("routine-editor-title").textContent = `${modeLabel} 설정`;
    for (const tab of tabs) {
      const selected = tab.dataset.editorRoutine === editorRoutineId;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      const panel = byId(tab.getAttribute("aria-controls"));
      if (selected && fields.parentElement !== panel) panel.append(fields);
      panel.hidden = !selected;
      panel.inert = !selected;
    }
    for (const node of fields.querySelectorAll("[data-morning-only]")) {
      node.hidden = editorRoutineId !== "morning";
      for (const input of node.querySelectorAll("input")) input.disabled = node.hidden;
    }
    for (const button of fields.querySelectorAll("[data-theme-choice]")) {
      const selected = button.dataset.themeChoice === settings.theme;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    }
    const inputs = { "input-child-name": settings.childName, "input-school-label": settings.schoolLabel,
      "input-prep-start": settings.prepStartTime, "input-departure-time": settings.departureTime };
    for (const [id, value] of Object.entries(inputs)) if (!fieldTickets.has(id) && dom.activeElement !== byId(id)) byId(id).value = value || "";
    if (!fieldTickets.has("chk-sound")) byId("chk-sound").checked = settings.soundEnabled;
    if (!fieldTickets.has("chk-final-jingle")) byId("chk-final-jingle").checked = feedback.finalJingle;
    if (!fieldTickets.has("chk-reduce-motion")) byId("chk-reduce-motion").checked = feedback.reduceMotion;
    byId("media-pool-theme-label").textContent = `${modeLabel} · 현재 테마: ${assets.THEMES[settings.theme].badge}`;
    byId("routine-action-target").textContent = `대상: ${target.dateKey} (서울) · ${modeLabel}`;
    byId("btn-parent-reset").textContent = `${modeLabel} 도장 초기화`;
    byId("btn-parent-undo").textContent = `${modeLabel} 도장 취소`;
    byId("btn-parent-undo").disabled = !run?.doneOrder?.length;
    byId("coat-actions").hidden = editorRoutineId !== "after_school";
    byId("btn-coat-skip").disabled = run?.steps?.outerwear_away === "done";
    byId("btn-coat-skip").textContent = run?.steps?.outerwear_away === "skipped" ? "겉옷 다시 하기" : "겉옷 오늘 생략";
    const mirror = getMirrorStatus();
    byId("mirror-status").textContent = typeof mirror === "string" ? mirror : mirror?.message
      || (mirror?.paused ? `서버 사본 전송을 중지했습니다 (${mirror.error || "충돌 확인 필요"}). 기기 자료는 유지됩니다.`
        : mirror?.available ? `서버 사본 리비전: ${mirror.serverRevision ?? "확인 중"}` : "이 기기의 저장 자료를 사용합니다.");
    byId("btn-retry-mirror").hidden = !(mirror?.retryable ?? (mirror?.available && mirror.paused));
    try { await refreshMedia(target); }
    catch (error) { if (isVisible(target)) note(error.message, "media-pool-status"); }
  }

  function selectTab(routineId, focus = false) {
    routineStepIds(routineId);
    editorRoutineId = routineId;
    generation += 1;
    fieldTickets.clear();
    byId("media-upload-summary").hidden = true;
    note("현재 모드·테마·날짜에 저장한 그림을 표시합니다.", "media-pool-status");
    const result = render();
    if (focus || tabs.includes(dom.activeElement)) tabs.find((tab) => tab.dataset.editorRoutine === routineId)?.focus();
    return result;
  }

  function saveForm(target = capture()) {
    const current = getRoutineSettings(getDocument(), target.routineId);
    const preferencesPatch = {};
    const feedbackPatch = {};
    const fieldsById = { "input-child-name": "childName", ...(target.routineId === "morning"
      ? { "input-school-label": "schoolLabel", "input-prep-start": "prepStartTime", "input-departure-time": "departureTime" } : {}) };
    for (const [id, key] of Object.entries(fieldsById)) {
      const input = byId(id);
      if (!input.checkValidity()) { input.reportValidity(); return Promise.resolve(false); }
      const value = input.value.trim() || (key === "childName" ? "친구야" : key === "schoolLabel" ? "어린이집" : current[key]);
      if (value !== current[key]) preferencesPatch[key] = value;
    }
    if (byId("chk-sound").checked !== current.soundEnabled) preferencesPatch.soundEnabled = byId("chk-sound").checked;
    for (const [id, key] of [["chk-final-jingle", "finalJingle"], ["chk-reduce-motion", "reduceMotion"]]) {
      if (byId(id).checked !== current.feedback?.[key]) feedbackPatch[key] = byId(id).checked;
    }
    if (!Object.keys(preferencesPatch).length && !Object.keys(feedbackPatch).length) return pending.then(() => true);
    return enqueue(async () => {
      await send(target, "updatePreferences", updatePayload({ preferencesPatch, feedbackPatch }));
      if (isVisible(target)) await render();
    });
  }

  function saveField(id) {
    const target = capture();
    const input = byId(id);
    if (!input.checkValidity()) { input.reportValidity(); return; }
    const keys = { "input-child-name": "childName", "input-school-label": "schoolLabel",
      "input-prep-start": "prepStartTime", "input-departure-time": "departureTime", "chk-sound": "soundEnabled",
      "chk-final-jingle": "finalJingle", "chk-reduce-motion": "reduceMotion" };
    const key = keys[id];
    const value = input.type === "checkbox" ? input.checked : input.value.trim()
      || (key === "childName" ? "친구야" : key === "schoolLabel" ? "어린이집" : getRoutineSettings(getDocument(), target.routineId)[key]);
    const patch = ["finalJingle", "reduceMotion"].includes(key) ? { feedbackPatch: { [key]: value } }
      : { preferencesPatch: { [key]: value } };
    const ticket = ++fieldTicket;
    fieldTickets.set(id, ticket);
    enqueue(async () => {
      await send(target, "updatePreferences", updatePayload(patch));
      if (fieldTickets.get(id) === ticket) fieldTickets.delete(id);
      if (isVisible(target)) await render();
    }).then(() => { if (fieldTickets.get(id) === ticket) fieldTickets.delete(id); });
  }

  for (const tab of tabs) {
    listen(tab, "click", () => selectTab(tab.dataset.editorRoutine));
    listen(tab, "keydown", (event) => {
      const index = tabs.indexOf(tab);
      const next = { ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
      if (next !== undefined) { event.preventDefault(); selectTab(tabs[next].dataset.editorRoutine, true); }
    });
  }
  for (const id of ["input-child-name", "input-school-label", "input-prep-start", "input-departure-time", "chk-sound", "chk-final-jingle", "chk-reduce-motion"]) {
    listen(byId(id), "change", () => { saveField(id); });
  }
  for (const button of fields.querySelectorAll("[data-theme-choice]")) listen(button, "click", () => {
    const target = capture();
    enqueue(async () => {
      await send(target, "updatePreferences", updatePayload({ preferencesPatch: { theme: button.dataset.themeChoice } }));
      const selected = { ...target, themeId: button.dataset.themeChoice, expectedRevision: getDocument().revision };
      await updateSelection(selected);
      await onMediaChange(selected, { reason: "theme" });
      if (isVisible(target)) { generation += 1; await render(); }
    });
  });
  for (const [id, type] of [["btn-parent-reset", "resetRoutine"], ["btn-parent-undo", "undo"], ["btn-coat-skip", "setCoatSkipped"]]) {
    listen(byId(id), "click", () => {
      const target = capture();
      const run = getDocument().days?.[target.dateKey]?.[target.routineId];
      const payload = type === "undo" ? { expectedStepId: run?.doneOrder?.at(-1) }
        : type === "setCoatSkipped" ? { skipped: run?.steps?.outerwear_away !== "skipped" } : {};
      enqueue(async () => { await send(target, type, payload); if (isVisible(target)) await render(); });
    });
  }
  let batchTarget;
  listen(byId("input-batch-media"), "click", () => { batchTarget = capture(); });
  listen(byId("input-batch-media"), "change", (event) => {
    const target = batchTarget || capture();
    batchTarget = null;
    const files = [...(event.target.files || [])];
    event.target.value = "";
    if (files.length) enqueue(() => importFiles(target, files));
  });
  listen(byId("btn-clear-theme-media"), "click", () => {
    const target = capture();
    enqueue(async () => {
      await media.clearRoutineMedia(target);
      await updateSelection(target);
      await onMediaChange(target, { reason: "clear-theme" });
      if (isVisible(target)) await render();
    });
  });
  listen(byId("btn-reroll-media"), "click", () => {
    const target = capture();
    enqueue(async () => {
      const pool = await media.loadRoutineMedia(target);
      const document = getDocument();
      const settings = getRoutineSettings(document, target.routineId);
      const steps = routineStepIds(target.routineId);
      const fixed = (stepId) => target.routineId === "after_school"
        ? document.afterSchoolImagesByTheme?.[target.themeId]?.[stepId] || document.afterSchoolImages?.[stepId]
        : settings.customImages?.[stepId];
      const counts = steps.map((stepId) => pool[stepId]?.length || 0);
      const total = counts.reduce((sum, count) => sum + count, 0);
      const candidates = steps.filter((stepId, index) => counts[index] >= 2);
      const visible = candidates.filter((stepId) => Boolean(assets.THEMES[target.themeId]?.preferThemeMedia) || !fixed(stepId));
      await updateSelection(target, true);
      await onMediaChange(target, { reason: "reroll" });
      if (isVisible(target)) {
        await render();
        const name = assets.THEMES[target.themeId].name;
        const message = !total ? `${name} 테마에 등록된 행동 그림이 없습니다. 먼저 ZIP이나 파일을 추가해 주세요.`
          : !candidates.length ? `${name} 테마는 단계별로 1개만 있어 바꿀 다른 그림이 없습니다. (2개 이상 등록 시 랜덤 변경)`
            : !visible.length ? "후보가 있는 단계에 섹션 6 고정 그림이 설정되어 있습니다. 랜덤 그림을 표시하려면 해당 단계의 고정 그림을 초기화해 주세요."
              : `${name} 테마 그림을 새로 뽑았습니다.`;
        note(`${message} (모음 ${total}개 · 변경 가능 ${visible.length}단계)`, "media-pool-status");
      }
    });
  });
  for (const button of fields.querySelectorAll("[data-preview-sound]")) listen(button, "click", () => {
    const target = capture();
    enqueue(() => {
      const settings = getRoutineSettings(getDocument(), target.routineId);
      const run = getDocument().days?.[target.dateKey]?.[target.routineId];
      return onPreviewSound(button.dataset.previewSound, { ...target, settings, feedback: settings.feedback,
        doneCount: Object.values(run?.steps || {}).filter((value) => value === "done").length });
    });
  });
  listen(byId("btn-retry-mirror"), "click", () => enqueue(async () => { await onRetryMirror(); await render(); }));
  const discardAndClose = async () => { await pending; await onClose(); saveError = null; };
  const saveAndClose = async () => {
    if (confirming) return;
    confirming = true;
    const target = capture();
    try {
      let saved;
      do {
        await Promise.all([...fileReads]);
        const queued = pending;
        saved = await queued;
        if (queued === pending && !fileReads.size) break;
      } while (!destroyed);
      if (!saved || saveError || destroyed) return;
      const current = getEditorContext();
      if (current.routineId !== target.routineId || current.dateKey !== target.dateKey) return;
      if (await saveForm(target) && !saveError) await onClose();
    } finally { confirming = false; }
  };
  listen(byId("btn-close-dialog"), "click", discardAndClose);
  listen(byId("btn-save-close"), "click", saveAndClose);
  listen(dialog, "cancel", (event) => { event.preventDefault(); discardAndClose(); });
  listen(dialog, "close", () => { generation += 1; releaseUrls(); });
  listen(byId("btn-open-routine"), "click", () => {
    const target = { ...capture(), dateKey: seoulDateKey(now()) };
    enqueue(async () => {
      if (saveError && !(saveError.commandType === "selectRoutine" && activeErrorVersion === errorVersion)) throw saveError;
      await send(target, "selectRoutine", {});
      await onClose({ selectedRoutineId: target.routineId, context: { routineId: target.routineId, dateKey: target.dateKey } });
    });
  });

  return {
    open: async () => {
      await selectTab(getContext().routineId);
      if (!dialog.open) dialog.showModal();
      tabs.find((tab) => tab.dataset.editorRoutine === editorRoutineId)?.focus();
    },
    render, selectTab, getEditorContext,
    whenIdle: () => pending,
    destroy: () => { destroyed = true; generation += 1; releaseUrls(); listeners.splice(0).forEach((remove) => remove()); },
  };
}
