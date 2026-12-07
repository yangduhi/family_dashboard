import { getRoutine } from "./routines.js?release=v38";

// Presentation only. The app owns cards, gestures, persistence and committed effects.
export const AFTER_SCHOOL_STEPS = getRoutine("after_school").steps;

// Static native R6 artwork; no uploaded or child-specific data is embedded here.
const stroke = 'stroke="#5d4037" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"';
const svg = body => `<svg viewBox="0 0 200 200" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><circle cx="100" cy="100" r="88" fill="var(--weather-card-bg)"/>${body}</svg>`;
const ART = Object.freeze({
  shoes_away: svg(`<path d="M36 153h128" ${stroke}/><path d="M39 83q12 12 27 9l10 25 31 10q11 4 10 17H36q-7-15 3-61Z" fill="#ffab91" ${stroke}/><path d="M37 136h78M65 108l13-4m-6 14 14-4" fill="none" ${stroke}/><path d="M100 62q12 12 27 9l10 25 29 10q12 4 11 17H97q-7-15 3-61Z" fill="#81d4fa" ${stroke}/><path d="M98 115h77M126 88l13-4m-6 14 14-4" fill="none" ${stroke}/>`),
  outerwear_away: svg(`<path d="M92 48q0-17 12-16t4 23l-45 20h80l-35-20" fill="none" ${stroke}/><path d="m75 63-26 17-20 54 26 11 15-34v57h64v-57l15 34 25-11-21-54-26-17-25 14Z" fill="#81d4fa" ${stroke}/><path d="m75 63 27 14-13 22-16-16m54-20-25 14 13 22 16-16M102 79v87M78 130v15m48-15v15" fill="none" ${stroke}/>`),
  bag_away: svg(`<path d="M79 57V45q21-16 42 0v12" fill="none" ${stroke}/><path d="M61 78Q38 79 45 142m94-64q23 1 16 64" fill="none" stroke="#5d4037" stroke-width="8"/><rect x="55" y="56" width="90" height="113" rx="27" fill="#ffd54f" ${stroke}/><path d="M57 95q43 16 86 0" fill="none" ${stroke}/><rect x="70" y="111" width="60" height="42" rx="12" fill="#ffb300" ${stroke}/><path d="M78 122h44m-8 0v9" fill="none" ${stroke}/><circle cx="100" cy="83" r="5" fill="#5d4037"/>`),
  wash_hands: svg(`<path d="M114 47v-9h42v13m-29-13V24" fill="none" ${stroke}/><path d="M114 47H87q-15 0-15 15v6h25v-6h17Z" fill="#81d4fa" ${stroke}/><path d="m82 80-4 9m14-8-2 10" stroke="#42a5f5" stroke-width="5" stroke-linecap="round"/><path d="m38 139 29-25q11-8 21 1l13 11 28-6q20-1 19 13l-40 23q-15 8-27 2l-23-6-12 9" fill="#ffe0bd" ${stroke}/><path d="m158 116-28-16q-12-6-23 3l-19 12q-9 9 4 15l29-10 20 13" fill="#ffe0bd" ${stroke}/><circle cx="106" cy="89" r="10" fill="white" stroke="#81d4fa" stroke-width="3"/><circle cx="123" cy="77" r="8" fill="white" stroke="#81d4fa" stroke-width="3"/><circle cx="139" cy="92" r="5" fill="white" stroke="#81d4fa" stroke-width="3"/>`),
});

export function afterSchoolArt(stepId) {
  return Object.hasOwn(ART, stepId) ? ART[stepId] : "";
}

export function afterSchoolAnnouncement(view) {
  const done = view.doneCount ?? 0;
  const skipped = view.skippedCount ?? 0;
  const instruction = view.isComplete ? "정리 끝! 이제 편하게 놀아요"
    : AFTER_SCHOOL_STEPS.find(step => step.id === view.activeStepId)?.instruction ?? "";
  return `${instruction}${instruction ? " · " : ""}${done}개 완료 · ${skipped}개 생략`;
}

const shellState = new WeakMap();
const HIDDEN_NATIVE = ".progress-band, .progress-track, .daycare-goal, #progress-fill, #track-mascot, #daycare-icon, #departure-badge";

export function applyRoutineShell({ context, view, themeId, root = document, announce = false }) {
  const shell = root.querySelector("#dashboard-shell");
  if (!shell) return null;
  let state = shellState.get(shell);
  if (!state) {
    state = { native: new Map(), lastAnnouncement: "" };
    shellState.set(shell, state);
  }
  const after = context.routineId === "after_school";
  shell.dataset.routineId = context.routineId;
  if (themeId) shell.dataset.routineTheme = themeId;
  for (const element of shell.querySelectorAll(HIDDEN_NATIVE)) {
    if (after) {
      if (!state.native.has(element)) state.native.set(element, {
        hidden: element.hidden, ariaHidden: element.getAttribute("aria-hidden"), inert: element.inert,
      });
      element.hidden = true;
      element.inert = true;
      element.setAttribute("aria-hidden", "true");
    } else if (state.native.has(element)) {
      const original = state.native.get(element);
      element.hidden = original.hidden;
      element.inert = original.inert;
      if (original.ariaHidden === null) element.removeAttribute("aria-hidden");
      else element.setAttribute("aria-hidden", original.ariaHidden);
      state.native.delete(element);
    }
  }
  let live = shell.querySelector("#after-school-status");
  if (after && !live) {
    live = shell.ownerDocument.createElement("div");
    live.id = "after-school-status";
    live.className = "after-school-live";
    live.setAttribute("role", "status");
    live.setAttribute("aria-live", "polite");
    live.setAttribute("aria-atomic", "true");
    shell.append(live);
  }
  if (live) {
    live.hidden = !after;
    if (!after) {
      live.textContent = "";
      state.lastAnnouncement = "";
    } else if (view && announce) {
      const message = afterSchoolAnnouncement(view);
      if (message !== state.lastAnnouncement) live.textContent = message;
      state.lastAnnouncement = message;
    }
  }
  return shell;
}

// Use on committed completion only. Rendering/restoration must not invoke this helper.
export function applyCompletionFeedback({ completionStepIds = [], playFinale = false }, { root = document } = {}) {
  const ids = new Set(completionStepIds);
  const cards = [...root.querySelectorAll("#cards-grid .step-card")];
  let effectIndex = 0;
  for (const card of cards) {
    card.classList.remove("stamp-sequence", "final-celebration");
    card.style.removeProperty("--stamp-wave-delay");
    if (!ids.has(card.dataset.stepId) || card.dataset.stepState !== "done") continue;
    card.style.setProperty("--stamp-wave-delay", `${600 + effectIndex * 265}ms`);
    effectIndex += 1;
    card.classList.add("stamp-sequence");
    if (playFinale) card.classList.add("final-celebration");
  }
  return effectIndex;
}

export function clearCompletionFeedback({ root = document } = {}) {
  for (const card of root.querySelectorAll("#cards-grid .step-card")) {
    card.classList.remove("stamp-sequence", "final-celebration", "just-stamped", "next-step-cue");
    card.style.removeProperty("--stamp-wave-delay");
  }
}
