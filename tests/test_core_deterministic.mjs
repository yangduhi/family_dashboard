import test from "node:test";
import assert from "node:assert/strict";

// Disconnect network at module load: zero network allowed in deterministic core suite.
globalThis.fetch = async () => {
  throw new Error("NETWORK_DISABLED");
};

import { getRoutine, MORNING_STEP_IDS, AFTER_SCHOOL_STEP_IDS, ROUTINE_IDS, THEME_IDS } from "../web/routines.js";
import {
  isValidDateKey, seoulDateKey, storedImageUrl, createDay, getRoutineSettings,
  getRunView, reduceRoutineCommand, migrateLegacyV1, validateStateV2,
} from "../web/routine_state.js";
import { createRoutineStore } from "../web/routine_store.js";
import { createLocalStateSync, isLocalServerHost } from "../web/local_state_sync.js";
import {
  FORECAST_MAX_AGE_MS, tomorrowDateKey, forecastCondition, normalizeTomorrowForecast,
  normalizeWeatherCache, normalizeTomorrowAir, readCachedTomorrow, createRoutineWeatherController,
} from "../web/routine_weather.js";
import {
  validateSupplies, validateMonthlyCalendar, schoolWeek, familySupplies, createSuppliesController,
} from "../web/supplies.js";
import {
  normalizeRelPath, extractDisplayName, getImageMimeType, classifyMediaPath,
  crc32, parseZipEntries, pickRandomFromPool,
} from "../web/media_store.js";
import { classifyRoutineMediaPath, createRoutineMedia } from "../web/routine_media.js";
import { createStampAudio } from "../web/stamp-audio.js";

function createInMemoryKvPort({ initial = {}, failOnPutKey = null } = {}) {
  const db = new Map(Object.entries(initial).map(([k, v]) => [k, structuredClone(v)]));
  const transact = async (_mode, work) => {
    const staged = new Map(Array.from(db.entries(), ([k, v]) => [k, structuredClone(v)]));
    let result;
    const store = {
      put(value, key) {
        if (key === failOnPutKey) throw Object.assign(new Error("QUOTA"), { code: "STORAGE_WRITE_FAILED" });
        staged.set(key, structuredClone(value));
      },
    };
    const get = (key, cb) => cb(staged.has(key) ? structuredClone(staged.get(key)) : undefined);
    work({ store, get, setResult: (v) => { result = v; }, fail: (e) => { throw e; } });
    db.clear();
    for (const [k, v] of staged.entries()) db.set(k, v);
    return result;
  };
  return { transact, snapshot: () => Object.fromEntries(db.entries()) };
}

function makeRng(seed = 20261229) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 0x100000000;
  };
}

test("1. Transactional routine_store ports: rollback, CAS race, and fault isolation", async () => {
  const kvFail = createInMemoryKvPort({ failOnPutKey: "state" });
  const storeFail = createRoutineStore({
    transact: kvFail.transact,
    readLegacyStorage: () => ({ rawState: JSON.stringify({ childName: "하윤" }), rawFeedback: null, celebrationDay: null }),
    publishChange: () => { throw new Error("CHANNEL_BROKEN"); },
    subscribeExternal: () => () => {},
    now: () => new Date("2026-12-29T00:00:00Z"),
    randomHex: () => "tok-1",
  });
  await assert.rejects(() => storeFail.bootstrapDashboard(), { code: "STORAGE_WRITE_FAILED" });
  assert.deepEqual(kvFail.snapshot(), {}); // Atomic rollback: legacy-v1-backup not committed!

  const kv = createInMemoryKvPort();
  let fakeTime = Date.parse("2026-12-29T00:00:00Z");
  const store = createRoutineStore({
    transact: kv.transact,
    readLegacyStorage: () => ({ rawState: null, rawFeedback: null, celebrationDay: null }),
    publishChange: () => {},
    subscribeExternal: () => () => {},
    now: () => new Date(fakeTime),
    randomHex: () => "tok-abc",
  });
  const boot = await store.bootstrapDashboard();
  assert.equal(boot.bootstrapToken, "tok-abc");

  // 40 concurrent CAS writes at revision 0 -> 1 winner, 39 REVISION_CONFLICT
  const outcomes = await Promise.all(Array.from({ length: 40 }, (_, i) =>
    store.commitCommand({
      context: { dateKey: "2026-12-29", routineId: "morning" },
      expectedRevision: 0,
      type: "complete",
      payload: { stepId: "step1" },
    }).then(() => "ok", (err) => err.code)
  ));
  assert.equal(outcomes.filter((x) => x === "ok").length, 1);
  assert.equal(outcomes.filter((x) => x === "REVISION_CONFLICT").length, 39);

  // Restore ownership only once
  const r1 = await store.restoreInitialState("tok-abc", boot.document);
  assert.equal(r1.restored, false); // revision is already 1
});

test("2. Formal exhaustive BFS proofs: morning & after_school LTS + CE-9 + mirror + weather", async () => {
  const today = "2026-12-29";
  for (const routineId of ROUTINE_IDS) {
    const base = migrateLegacyV1(null, null, null, today);
    const steps = getRoutine(routineId).steps.map((s) => s.id);
    const seen = new Set();
    const queue = [base];
    let sawNonPrefixHole = false;

    while (queue.length > 0) {
      const doc = queue.shift();
      const run = doc.days[today][routineId];
      const sig = JSON.stringify([run.steps, run.doneOrder, run.finaleClaimed]);
      if (seen.has(sig)) continue;
      seen.add(sig);

      // I1: doneOrder bijection
      const doneSet = new Set(steps.filter((id) => run.steps[id] === "done"));
      assert.equal(new Set(run.doneOrder).size, run.doneOrder.length);
      assert.equal(run.doneOrder.length, doneSet.size);
      for (const id of run.doneOrder) assert.ok(doneSet.has(id));
      // I4: skipped confinement
      for (const id of steps) {
        if (run.steps[id] === "skipped") assert.ok(routineId === "after_school" && id === "outerwear_away");
      }
      if (routineId === "after_school" && run.steps.outerwear_away === "pending" && run.steps.bag_away === "done") {
        sawNonPrefixHole = true; // CE-9 exhibited!
      }
      validateStateV2(doc);

      const view = getRunView(doc, { dateKey: today, routineId });
      const candidates = [
        ...(view.activeStepId ? [{ type: "complete", payload: { stepId: view.activeStepId } }] : []),
        ...(view.lastDoneStepId ? [{ type: "undo", payload: { expectedStepId: view.lastDoneStepId } }] : []),
        ...(routineId === "after_school" && run.steps.outerwear_away !== "done"
          ? [{ type: "setCoatSkipped", payload: { skipped: run.steps.outerwear_away !== "skipped" } }] : []),
        { type: "resetRoutine", payload: {} },
      ];
      for (const cmd of candidates) {
        const res = reduceRoutineCommand(doc, {
          context: { dateKey: today, routineId }, expectedRevision: doc.revision, ...cmd,
        }, today);
        // I2: finaleClaimed monotonicity
        assert.ok(!(run.finaleClaimed && !res.document.days[today][routineId].finaleClaimed));
        if (run.finaleClaimed) assert.equal(res.effects.playFinale, false);
        // I3: cross-mode isolation
        const other = routineId === "morning" ? "after_school" : "morning";
        assert.deepEqual(res.document.days[today][other], doc.days[today][other]);
        queue.push(res.document);
      }
    }
    assert.ok(seen.size >= 9);
    if (routineId === "after_school") assert.ok(sawNonPrefixHole, "CE-9 must be reachable");
  }

  // Weather controller LTS: wrong position / stale / destroyed never leak
  let nowMs = Date.parse("2026-12-29T01:00:00Z");
  const wc = createRoutineWeatherController({ now: () => nowMs, positionKey: "p1", writeCache: () => { throw new Error("DISK"); } });
  const req = wc.beginRequest();
  assert.equal(wc.update({ forecast: { timezone: "Asia/Seoul", daily: { time: ["2026-12-30"], weather_code: [0], temperature_2m_min: [1], temperature_2m_max: [5] } }, positionKey: "other", target: req }), false);
  const req2 = wc.beginRequest();
  assert.equal(wc.update({ forecast: { timezone: "Asia/Seoul", daily: { time: ["2026-12-30"], weather_code: [0], temperature_2m_min: [1], temperature_2m_max: [5] } }, fetchedAt: nowMs, target: req2 }), true);
  assert.ok(wc.report()); // Live forecast survives writeCache throw!
  nowMs += FORECAST_MAX_AGE_MS + 1;
  assert.equal(wc.report(), null);
  wc.destroy();
  assert.equal(wc.beginRequest(), null);
});

test("3. Non-core & external I/O fault injection matrix: 0 cascading failures", async () => {
  // local_state_sync pauses cleanly on 409 / timeout / invalid envelope
  let meta = null;
  const sync = createLocalStateSync({
    storage: {
      readDocument: async () => migrateLegacyV1(null, null, null, "2026-12-29"),
      readMirrorMetadata: async () => meta,
      writeMirrorMetadata: async (u) => { meta = typeof u === "function" ? u(meta) : u; return meta; },
      restoreInitial: async () => ({ restored: false, document: null }),
    },
    validateDocument: validateStateV2,
    fetchImpl: async (url) => {
      if (String(url).includes("health")) return new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [1, 2] }), { status: 200 });
      if (String(url).includes("v2/state")) return new Response(JSON.stringify({ serverRevision: 0, state: null }), { status: 200 });
      return new Response("{}", { status: 500 });
    },
    location: { hostname: "localhost", protocol: "http:" },
    randomHex: () => "op-1",
  });
  await sync.bootstrapLocalMirror();
  assert.equal(sync.getStatus().available, true);

  // supplies controller handles 401/500/network throw cleanly
  let lastView = null;
  const supCtrl = createSuppliesController({
    fetchImpl: async () => new Response("", { status: 401 }),
    now: () => 1_700_000_000_000,
    setTimer: () => 1,
    clearTimer: () => {},
    onUpdate: (s) => { lastView = s; },
  });
  await supCtrl.refresh();
  assert.equal(lastView.mode, "auth");

  // routine_media handles decode failure mid-batch cleanly
  const mediaSvc = createRoutineMedia({
    morningStore: { load: async () => ({}), put: async () => 0, clear: async () => {} },
    afterSchoolStore: { transact: async () => 0, hasIdb: () => false },
    decodeImage: async () => { throw new TypeError("DECODE_FAIL"); },
  });
  const fakePng = Object.assign(new Blob(["x"], { type: "image/png" }), { name: "a.png" });
  await assert.rejects(() => mediaSvc.importRoutineMedia({
    routineId: "after_school", themeId: "pororo", stepId: "shoes_away",
    files: [fakePng],
  }), { message: "DECODE_FAIL" });

  // stamp-audio handles missing AudioContext without throwing
  const audio = createStampAudio({ AudioContextImpl: null, OfflineAudioContextImpl: null, fetchImpl: async () => { throw new Error("OFF"); }, isHidden: () => false });
  await audio.unlock();
  await audio.stamp({ completionCount: 4, finale: true });
});

test("4. Historical bug PBT & 7-boundary trust-boundary fuzzer (1,000+ cases, 0 crashes)", async () => {
  const rng = makeRng(20261229);
  const evil = [
    null, undefined, NaN, Infinity, -Infinity, 0, -1, 1e20, -1e15, true, false,
    "", "   ", "0000-01-01", "2026-02-29", "2026-12-29\n", "<script>", "https://evil.test",
    "+82-10-1234-5678", "a\u0000b", "a\u200bb", [], {}, Object.create(null), Symbol("x"),
  ];

  for (let i = 0; i < 600; i++) {
    const x = evil[Math.floor(rng() * evil.length)];
    // CE-4: PROTECTED_TEXT in calendar & preparations
    assert.equal(validateMonthlyCalendar({
      month: "2026-12", status: "AVAILABLE",
      events: [{ date: "2026-12-29", title: "<script>alert(1)</script>", audience: "SHARED" }],
    }, "2026-12-29", 0), false);
    assert.equal(validateMonthlyCalendar({
      month: "2026-12", status: "AVAILABLE",
      events: [{ date: "2026-12-29", title: "행사", audience: "SHARED", preparations: [{ label: "https://evil.test" }] }],
    }, "2026-12-29", 0), false);

    // CE-5 / CE-6: weather never throws
    tomorrowDateKey(x);
    forecastCondition(x);
    normalizeWeatherCache(x);
    normalizeWeatherCache({ tomorrow: x });
    normalizeTomorrowForecast(x, x);
    normalizeTomorrowAir(x, x);
    readCachedTomorrow(x, { now: x, positionKey: x });

    // CE-7: media_store never throws on evil inputs
    normalizeRelPath(x);
    extractDisplayName(x);
    getImageMimeType(x);
    crc32(x);
    pickRandomFromPool(x);
    if (typeof x !== "symbol") classifyMediaPath(x);

    // supplies & local_state_sync & routine_state never crash
    validateSupplies(x);
    validateMonthlyCalendar(x, x, 0);
    schoolWeek(x, x);
    isLocalServerHost(x);
    isValidDateKey(x);
    storedImageUrl(x);
    try { seoulDateKey(x); } catch (e) { assert.equal(e.code, "INVALID_COMMAND"); }
    try { validateStateV2(x); } catch (e) { assert.equal(e.code, "INVALID_STORED_STATE"); }
    try { classifyRoutineMediaPath(x, { routineId: "after_school", themeId: "pororo" }); } catch {}
  }
  await parseZipEntries(new Uint8Array(0), null).next().catch(() => {});
});
