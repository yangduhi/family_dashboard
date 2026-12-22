import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { validateSupplies, validateMonthlyCalendar } from "../web/supplies.js";

const ready = JSON.parse(readFileSync(new URL("fixtures/supplies-today.json", import.meta.url)));
const suppliesSrc = readFileSync(new URL("../web/supplies.js", import.meta.url), "utf8");
const appSrc = readFileSync(new URL("../web/app.js", import.meta.url), "utf8");

test("S7 Resilience 1-14: Adaptive Polling & Evening D+1 Date Boundaries (14 cases)", () => {
  // 1-2: 19:59:59 KST rejects D+1, 20:00:00 KST accepts D+1
  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2026-11-21",
    serverNow: "2026-11-20T19:59:59+09:00",
    evaluatedAt: "2026-11-20T19:59:59+09:00",
    checkedAt: "2026-11-20T19:55:00+09:00",
    publishedAt: "2026-11-20T19:56:00+09:00",
    latestAttempt: null,
  }), false, "1. 19:59:59 KST must reject D+1");

  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2026-11-21",
    serverNow: "2026-11-20T20:00:00+09:00",
    evaluatedAt: "2026-11-20T20:00:00+09:00",
    checkedAt: "2026-11-20T20:00:00+09:00",
    publishedAt: "2026-11-20T20:00:00+09:00",
    latestAttempt: null,
  }), true, "2. 20:00:00 KST must accept D+1");

  // 3-4: 22:30 KST rejects D+2 and D-1
  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2026-11-22",
    serverNow: "2026-11-20T22:30:00+09:00",
    evaluatedAt: "2026-11-20T22:30:00+09:00",
    checkedAt: "2026-11-20T20:55:00+09:00",
    publishedAt: "2026-11-20T20:56:00+09:00",
    latestAttempt: null,
  }), false, "3. 22:30 KST must reject D+2");

  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2026-11-19",
    serverNow: "2026-11-20T22:30:00+09:00",
    evaluatedAt: "2026-11-20T22:30:00+09:00",
    checkedAt: "2026-11-20T20:55:00+09:00",
    publishedAt: "2026-11-20T20:56:00+09:00",
    latestAttempt: null,
  }), false, "4. 22:30 KST must reject D-1");

  // 5-6: Year boundary rollover 2026-12-31 20:05 KST -> accepts 2027-01-01, rejects 2027-01-02
  const yearItem = { ...ready.items[0], applicableDate: "2027-01-01", sourceDate: "2026-12-31" };
  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2027-01-01",
    serverNow: "2026-12-31T20:05:00+09:00",
    evaluatedAt: "2026-12-31T20:05:00+09:00",
    checkedAt: "2026-12-31T20:01:00+09:00",
    publishedAt: "2026-12-31T20:02:00+09:00",
    latestAttempt: null,
    items: [yearItem],
  }), true, "5. Year-end rollover 2026-12-31 20:05 KST accepts 2027-01-01");

  assert.equal(validateSupplies({
    ...ready,
    targetDate: "2027-01-02",
    serverNow: "2026-12-31T20:05:00+09:00",
    evaluatedAt: "2026-12-31T20:05:00+09:00",
    checkedAt: "2026-12-31T20:01:00+09:00",
    publishedAt: "2026-12-31T20:02:00+09:00",
    latestAttempt: null,
    items: [{ ...yearItem, applicableDate: "2027-01-02" }],
  }), false, "6. Year-end rollover rejects 2027-01-02");

  // 7-10: Invalid targetDate formats
  for (const badDate of ["2026-02-30", "", null, "2026-11-21; DROP TABLE x"]) {
    assert.equal(validateSupplies({ ...ready, targetDate: badDate }), false, `Invalid date: ${badDate}`);
  }

  // 11-14: Previous-evening checkedAt boundaries for next-morning display
  assert.equal(validateSupplies({ ...ready, checkedAt: "2026-11-20T19:59:59+09:00", publishedAt: "2026-11-20T20:00:00+09:00" }), false, "11. 19:59:59 KST checkedAt rejected");
  assert.equal(validateSupplies({ ...ready, checkedAt: "2026-11-20T20:00:00+09:00", publishedAt: "2026-11-20T20:00:00+09:00" }), true, "12. 20:00:00 KST checkedAt accepted");
  assert.equal(validateSupplies({ ...ready, checkedAt: "2026-11-20T23:59:59+09:00", publishedAt: "2026-11-20T23:59:59+09:00" }), true, "13. 23:59:59 KST checkedAt accepted");
  assert.equal(validateSupplies({ ...ready, checkedAt: "2026-11-21T07:05:00+09:00", publishedAt: "2026-11-21T07:04:00+09:00" }), false, "14. publishedAt < checkedAt rejected");
});

test("S7 Resilience 15-26: Corrupted Payloads, XSS & Malformed Calendar Defense (12 cases)", () => {
  const badPayloads = [
    ["15. null payload", null],
    ["16. array payload", []],
    ["17. string payload", "ok"],
    ["18. number payload", 42],
    ["19. missing items", { ...ready, items: undefined }],
    ["20. non-array items", { ...ready, items: "앞치마" }],
    ["21. >200 items overflow", { ...ready, items: Array.from({ length: 201 }, (_, i) => ({ ...ready.items[0], label: `품목${i}` })) }],
    ["22. XSS script in label", { ...ready, items: [{ ...ready.items[0], label: "<script>alert(1)</script>" }] }],
    ["23. URL leak in condition", { ...ready, items: [{ ...ready.items[0], condition: "https://evil.example/a" }] }],
    ["24. phone leak in label", { ...ready, items: [{ ...ready.items[0], label: "010-1234-5678 연락" }] }],
    ["25. future serverNow vs checkedAt", { ...ready, checkedAt: "2026-11-21T23:59:59+09:00", publishedAt: "2026-11-21T23:59:59+09:00" }],
    ["26. invalid state enum", { ...ready, state: "UNKNOWN_STATE" }],
  ];
  for (const [name, payload] of badPayloads) {
    assert.equal(validateSupplies(payload), false, name);
  }
});

test("S7 Resilience 27-30: Frontend Adaptive Polling & SW Interval Contracts (4 cases)", () => {
  assert.ok(suppliesSrc.includes("function nextRefreshDelay()"), "27. nextRefreshDelay defined");
  assert.ok(suppliesSrc.includes("15 * 60 * 1000") || suppliesSrc.includes("900_000") || suppliesSrc.includes("900000"), "28. 15-min idle polling");
  assert.ok(suppliesSrc.includes("2 * 60 * 1000") || suppliesSrc.includes("120_000") || suppliesSrc.includes("120000"), "29. 2-min active polling");
  assert.ok(appSrc.includes("30 * 60 * 1000") || appSrc.includes("1_800_000") || appSrc.includes("1800000"), "30. 30-min sw.js check interval");
});
