import { STEP_META, THEMES } from "./assets.js?release=v43";

// @generated:start domain-spec:routines-constants
export const MORNING_STEP_IDS = Object.freeze(["step1", "step2", "step3", "step4"]);
export const AFTER_SCHOOL_STEP_IDS = Object.freeze(["shoes_away", "outerwear_away", "bag_away", "wash_hands"]);
export const ROUTINE_IDS = Object.freeze(["morning", "after_school"]);
export const THEME_IDS = Object.freeze(["babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot"]);
// @generated:end domain-spec:routines-constants

const afterSchoolTitles = ["신발 정리", "겉옷 정리", "가방 정리", "손 씻기"];
const afterSchoolInstructions = [
  "신발을 벗고 가지런히 놓아요", "겉옷을 정리해요", "가방을 정리해요", "손을 깨끗이 씻어요",
];
const definitions = {
  morning: {
    id: "morning", label: "등원", goalKind: "departure", completionText: "🏫 준비 끝! 이제 출발해요!",
    steps: STEP_META.map((step) => ({ ...step, shortTitle: step.title, instruction: step.title })),
  },
  after_school: {
    id: "after_school", label: "하원", completionText: "정리 끝! 이제 편하게 놀아요",
    steps: AFTER_SCHOOL_STEP_IDS.map((id, index) => ({
      id, number: index + 1, title: afterSchoolTitles[index], shortTitle: afterSchoolTitles[index],
      instruction: afterSchoolInstructions[index],
    })),
  },
};
for (const definition of Object.values(definitions)) {
  definition.steps.forEach(Object.freeze);
  Object.freeze(definition.steps);
  Object.freeze(definition);
}

export function getRoutine(routineId) {
  if (!Object.hasOwn(definitions, routineId)) {
    throw Object.assign(new Error("INVALID_COMMAND"), { code: "INVALID_COMMAND" });
  }
  return definitions[routineId];
}
