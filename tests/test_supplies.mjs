import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { schoolWeek, validateMonthlyCalendar, validateSupplies } from "../web/supplies.js";

const ready = JSON.parse(readFileSync(new URL("fixtures/supplies-today.json", import.meta.url)));

test("calendar validation binds every event to the displayed Seoul month", () => {
  const day = "2028-02-01";
  const event = { date: "2028-02-29", title: "음악 놀이", audience: "AGE_ONE" };
  const calendar = { month: "2028-02", status: "AVAILABLE", events: [event] };
  for (const audience of ["AGE_ONE", "INCLUDES_ONE", "SHARED", "OTHER", "UNCONFIRMED"]) {
    assert.ok(validateMonthlyCalendar({ ...calendar, events: [{ ...event, audience, time: "10:00" }] }, day));
  }
  for (const change of [{ date: "2028-03-01" }, { date: "2028-02-30" }, { time: "24:00" },
    { audience: "ALL" }, { rawText: "test" }]) {
    assert.equal(validateMonthlyCalendar({ ...calendar, events: [{ ...event, ...change }] }, day), false);
  }
  assert.equal(validateMonthlyCalendar(calendar, "2028-03-01"), false);
  assert.equal(validateMonthlyCalendar({ ...calendar, status: "PENDING" }, day), false);
  assert.ok(validateMonthlyCalendar({ ...calendar, status: "PENDING", events: [] }, day));
});

test("Seoul school weeks span Monday to Friday across the year boundary", () => {
  const week = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"];
  for (const target of week) {
    assert.deepEqual(schoolWeek(target, new Date(target + "T19:59:59+09:00")), week);
  }
  const upcoming = ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08"];
  assert.deepEqual(schoolWeek("2027-01-01", new Date("2027-01-01T11:00:00Z")), upcoming);
  for (const target of ["2027-01-02", "2027-01-03", "2027-01-04"]) {
    assert.deepEqual(schoolWeek(target, new Date(target + "T00:00:00+09:00")), upcoming);
  }
});

test("activity supplies carry their own deadline and explicit age-one participation", () => {
  const event = {date: "2027-01-01", title: "김장 활동", audience: "SHARED",
    ageOneParticipation: "CONFIRMED", preparations: [{label: "어린이 위생장갑"}, {label: "앞치마", dueDate: "2026-12-30"}]};
  const valid = row => validateMonthlyCalendar({month: "2027-01", status: "NEEDS_REVIEW", events: [row]}, "2026-12-31", 1);
  assert.ok(valid(event));
  for (const change of [{ageOneParticipation: true}, {ageOneParticipation: "UNKNOWN"}, {audience: "OTHER"},
    {preparations: []}, {preparations: null}, {preparations: [{label: " "}]}, {preparations: [{label: "가".repeat(161)}]},
    {preparations: [{label: "옷", dueDate: "2026-02-30"}]}, {preparations: [{label: "옷", rawText: "x"}]},
    {preparations: [{label: "옷", dueDate: "2026-12-30"}, {dueDate: "2026-12-30", label: "옷"}]},
    {preparations: Array.from({length: 26}, (_, i) => ({label: String(i)}))}]) {
    assert.equal(valid({...event, ...change}), false);
  }
});

test("does not assign a rolled-over bulletin date to an unrelated weekday", () => {
  const row = { kind: "PREPARATION", title: "여벌 옷", detail: "", status: "VERIFIED",
    sourceDate: ready.targetDate, date: "2027-02-29" };
  assert.equal(validateSupplies({ ...ready, bulletins: [row] }), false);
});

test("accepts the versioned same-day contract and explicit empty or partial states", () => {
  assert.equal(validateSupplies(ready), true);
  assert.equal(validateSupplies({ ...ready, state: "EMPTY", items: [] }), true);
  assert.equal(validateSupplies({ ...ready, state: "NEEDS_REVIEW", complete: false }), true);
});

test("rejects stale dates and misleading or invalid API results", () => {
  for (const fields of [
    { targetDate: "2026-11-20" },
    { serverNow: "2026-11-20T22:00:00" },
    { state: "READY", items: [] },
    { state: "EMPTY", complete: false, items: [] },
    { state: "AUTH_REQUIRED", complete: false },
    { checkedAt: null },
    { items: [{ ...ready.items[0], applicableDate: "2026-11-20" }] },
    { items: [{ ...ready.items[0], sourceType: "unknown" }] },
    { items: [{ ...ready.items[0], sourceRef: "" }] },
    { items: [{ ...ready.items[0], sourceDate: "2026-11-22" }] },
    { state: "toString" },
  ]) assert.equal(validateSupplies({ ...ready, ...fields }), false, JSON.stringify(fields));
});

test("consumer enforces required evidence, bounded fields and private-field exclusions", () => {
  for (const key of ["evaluatedAt", "reasonCode", "latestAttempt"]) {
    const data = {...ready};
    delete data[key];
    assert.equal(validateSupplies(data), false, key);
  }
  for (const change of [
    {rawBody: "synthetic-private-field"}, {evaluatedAt: "not-a-time"},
    {reasonCode: "untrusted free text"}, {latestAttempt: {status: "FAILED"}},
    {items: [{...ready.items[0], label: "x".repeat(201)}]},
    {items: [{...ready.items[0], quantity: ""}]},
    {items: [{...ready.items[0], condition: "x".repeat(1001)}]},
    {items: [{...ready.items[0], childName: "synthetic-private-field"}]},
    {dailyAssessment: {blockers: []}},
  ]) assert.equal(validateSupplies({...ready, ...change}), false, JSON.stringify(Object.keys(change)));
});

test("completion requires same-day or previous-evening (>=20:00 KST) ordered evidence and real timestamp dates", () => {
  assert.equal(validateSupplies({
    ...ready,
    checkedAt: "2026-11-20T11:25:00Z", // 2026-11-20 20:25 KST
    publishedAt: "2026-11-20T11:26:00Z", // 2026-11-20 20:26 KST
  }), true);
  // Evening (>=20:00 KST) preview for next day (targetDate = D+1) is valid
  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2026-11-21",
    serverNow: "2026-11-20T11:30:00Z", // 2026-11-20 20:30 KST
    evaluatedAt: "2026-11-20T11:30:00Z",
    checkedAt: "2026-11-20T11:25:00Z",
    publishedAt: "2026-11-20T11:26:00Z",
    latestAttempt: null,
  }), true);
  // Before 20:00 KST, next-day targetDate is still rejected
  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2026-11-21",
    serverNow: "2026-11-20T10:59:00Z", // 2026-11-20 19:59 KST
    evaluatedAt: "2026-11-20T10:59:00Z",
    checkedAt: "2026-11-20T10:55:00Z",
    publishedAt: "2026-11-20T10:56:00Z",
    latestAttempt: null,
  }), false);
  for (const change of [
    {checkedAt: "2026-11-19T20:27:00Z"}, {publishedAt: "2026-11-19T20:29:00Z"},
    {checkedAt: "2026-11-20T10:59:59Z", publishedAt: "2026-11-20T10:59:59Z"}, // 19:59:59 KST (too early)
    {checkedAt: "2026-11-20T23:00:00Z"}, {publishedAt: "2026-11-20T20:26:00Z"},
    {evaluatedAt: "2026-11-20T23:00:00Z"},
    {checkedAt: "2026-02-30T00:00:00Z"},
  ]) assert.equal(validateSupplies({...ready, ...change}), false, JSON.stringify(change));
});

test("EMPTY cannot override unresolved evidence or explicit same-day preparations", () => {
  const empty = {...ready, state: "EMPTY", items: []};
  const row = {kind: "PREPARATION", status: "VERIFIED", date: ready.targetDate,
    title: "합성 준비물", detail: "제출", sourceDate: ready.targetDate};
  const issues = {unread: 0, detailUnverified: 0, attachmentUnverified: 0, instructionsUnverified: 0};
  for (const change of [
    {dailyAssessment: {blockers: ["SOURCE_PROOF_MISSING"], documentIssues: issues}},
    {dailyAssessment: {blockers: [], documentIssues: {...issues, attachmentUnverified: 1}}},
    {bulletins: [row]}, {weekPreparations: [row]},
    {monthlyCalendar: {month: ready.targetDate.slice(0, 7), status: "AVAILABLE", events: [
      {date: ready.targetDate, title: "합성 행사", audience: "AGE_ONE",
        preparations: [{label: "합성 준비물", dueDate: ready.targetDate}]}]}},
  ]) assert.equal(validateSupplies({...empty, ...change}), false);
});

test("guardian confirmation preserves its source date and cannot hide verified instructions", () => {
  const guardian = {...ready, state: "NEEDS_REVIEW", complete: false, items: [],
    guardianConfirmation: {source: "GUARDIAN", sourceDate: ready.targetDate}};
  assert.equal(validateSupplies(guardian), true);
  assert.equal(validateSupplies({...guardian, guardianConfirmation: {source: "GUARDIAN", sourceDate: "2026-11-20"}}), true);
  assert.equal(validateSupplies({...guardian, guardianConfirmation: {source: "GUARDIAN", sourceDate: "2026-11-22"}}), false);
  assert.equal(validateSupplies({...guardian, state: "PENDING"}), true);
  assert.equal(validateSupplies({...guardian, state: "AUTH_REQUIRED"}), false);
  assert.equal(validateSupplies({...guardian, weekPreparations: [{kind: "PREPARATION", status: "VERIFIED",
    date: ready.targetDate, title: "합성 품목", detail: "", sourceDate: ready.targetDate}]}), false);
});

test("future source dates and private bulletin fields are rejected", () => {
  const row = {kind: "INFORMATION", status: "VERIFIED", date: "2026-11-23", title: "합성 안내",
    detail: "", sourceDate: ready.targetDate};
  assert.equal(validateSupplies({...ready, bulletins: [{...row, sourceDate: "2026-11-22"}]}), false);
  assert.equal(validateSupplies({...ready, bulletins: [{...row, rawText: "synthetic-private-field"}]}), false);
});

test("private decision fields require the injected overlay and its validator", async () => {
  const payload = {...ready, decisionSchemaVersion: 2, verifiedActions: [], heldItems: [],
    components: {supplies: {status: "VERIFIED", complete: true}}, classificationFingerprint: "a".repeat(64)};
  assert.equal(validateSupplies(payload), false);
  const source = readFileSync(new URL("../web/supplies.js", import.meta.url), "utf8");
  // A minimal injected validator isolates the optional hook from the public consumer.
  const validator = `function validFamilyActionPayload(data) {
    return data.decisionSchemaVersion === 2 && Array.isArray(data.verifiedActions) && data.verifiedActions.length === 0;
  }\n`;
  const injected = source.replace("  return data.items.every(",
    "  if (!validFamilyActionPayload(data)) return false;\n  return data.items.every(");
  const overlay = await import("data:text/javascript;base64," + Buffer.from(validator + injected).toString("base64"));
  assert.equal(overlay.validateSupplies(payload), true);
  assert.equal(overlay.validateSupplies({...payload, verifiedActions: [{}]}), false);
  assert.equal(overlay.validateSupplies({...payload, rawBody: "synthetic-private-field"}), false);
});
