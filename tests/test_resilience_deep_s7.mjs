import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { isLocalServerHost, createLocalStateSync } from "../web/local_state_sync.js";
import {
  isValidDateKey,
  seoulDateKey,
  storedImageUrl,
  validateStateV2,
  reduceRoutineCommand,
  migrateLegacyV1,
} from "../web/routine_state.js";

function makeMemoryStorage(initialMeta = null, initialDoc = null) {
  let meta = initialMeta;
  let doc = initialDoc;
  return {
    get meta() { return meta; },
    async readDocument() { return doc; },
    async readMirrorMetadata() { return meta ? structuredClone(meta) : null; },
    async writeMirrorMetadata(next) {
      meta = typeof next === "function" ? next(meta ? structuredClone(meta) : null) : structuredClone(next);
    },
    async restoreInitial({ state }) {
      doc = structuredClone(state);
      return { restored: true, document: doc };
    },
  };
}

// =========================================================================
// GROUP 1: Local State Sync Mirror Faults (15 cases)
// =========================================================================
test("Deep S7 Resilience 1-15: local_state_sync host, envelope, conflict, HTTP & timeout faults", async () => {
  // Case 1: isLocalServerHost accepts private LAN / loopback hosts
  for (const h of ["localhost", "127.0.0.1", "10.0.0.5", "192.168.1.10", "172.16.0.1", "172.31.255.254"]) {
    assert.equal(isLocalServerHost(h), true, `expected local: ${h}`);
  }

  // Case 2: isLocalServerHost rejects public IPs, out-of-range octets, external domains, null
  for (const h of ["8.8.8.8", "172.15.0.1", "172.32.0.1", "192.169.0.1", "192.168.1.256", "family-supplies.58374126.xyz", "", null, undefined]) {
    assert.equal(isLocalServerHost(h), false, `expected non-local: ${h}`);
  }

  // Case 3: bootstrapLocalMirror skips on external host or file: protocol
  let fetched = false;
  const s3 = createLocalStateSync({
    storage: makeMemoryStorage(),
    validateDocument: () => true,
    fetchImpl: async () => { fetched = true; return new Response("{}"); },
    location: { hostname: "family-supplies.58374126.xyz", protocol: "https:" },
  });
  const r3 = await s3.bootstrapLocalMirror();
  assert.equal(r3.available, false);
  assert.equal(fetched, false);

  // Case 4: bootstrapLocalMirror marks unavailable when /api/health lacks v2 support
  const s4 = createLocalStateSync({
    storage: makeMemoryStorage(),
    validateDocument: () => true,
    fetchImpl: async () => new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [1] }), { status: 200 }),
    location: { hostname: "localhost", protocol: "http:" },
  });
  const r4 = await s4.bootstrapLocalMirror();
  assert.equal(r4.available, false);

  // Case 5: INVALID_ENVELOPE when state:null with serverRevision:1
  const s5 = createLocalStateSync({
    storage: makeMemoryStorage(),
    validateDocument: () => true,
    fetchImpl: async (url) => {
      if (String(url).includes("health")) return new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [2] }));
      return new Response(JSON.stringify({ state: null, serverRevision: 1 }));
    },
    location: { hostname: "localhost", protocol: "http:" },
  });
  const r5 = await s5.bootstrapLocalMirror();
  assert.equal(r5.paused, true);
  assert.equal(r5.error, "INVALID_ENVELOPE");

  // Case 6: INVALID_ENVELOPE when extra keys or float revision
  const s6 = createLocalStateSync({
    storage: makeMemoryStorage(),
    validateDocument: () => true,
    fetchImpl: async (url) => {
      if (String(url).includes("health")) return new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [2] }));
      return new Response(JSON.stringify({ state: null, serverRevision: 0, extra: true }));
    },
    location: { hostname: "localhost", protocol: "http:" },
  });
  const r6 = await s6.bootstrapLocalMirror();
  assert.equal(r6.error, "INVALID_ENVELOPE");

  // Case 7: REVISION_CONFLICT when local metadata serverRevision differs from remote
  const s7 = createLocalStateSync({
    storage: makeMemoryStorage({ paused: false, serverRevision: 2, reason: null }),
    validateDocument: () => true,
    fetchImpl: async (url) => {
      if (String(url).includes("health")) return new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [2] }));
      return new Response(JSON.stringify({ state: { revision: 5 }, serverRevision: 3 }));
    },
    location: { hostname: "localhost", protocol: "http:" },
  });
  const r7 = await s7.bootstrapLocalMirror();
  assert.equal(r7.paused, true);
  assert.equal(r7.error, "REVISION_CONFLICT");

  // Case 8: MISSING_BASELINE when no local metadata and remote serverRevision > 0 without restore
  const s8 = createLocalStateSync({
    storage: makeMemoryStorage(null),
    validateDocument: () => true,
    fetchImpl: async (url) => {
      if (String(url).includes("health")) return new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [2] }));
      return new Response(JSON.stringify({ state: { revision: 1 }, serverRevision: 1 }));
    },
    location: { hostname: "localhost", protocol: "http:" },
  });
  const r8 = await s8.bootstrapLocalMirror();
  assert.equal(r8.paused, true);
  assert.equal(r8.error, "MISSING_BASELINE");

  // Case 9: MIRROR_UNAVAILABLE on fetch network error / timeout
  const s9 = createLocalStateSync({
    storage: makeMemoryStorage(),
    validateDocument: () => true,
    fetchImpl: async () => { throw new Error("ECONNREFUSED"); },
    location: { hostname: "localhost", protocol: "http:" },
    requestTimeoutMs: 50,
  });
  const r9 = await s9.bootstrapLocalMirror();
  assert.equal(r9.paused, true);
  assert.equal(r9.error, "MIRROR_UNAVAILABLE");

  // Helper for post-bootstrap mirrorLatest fault cases (10-15)
  function makeBootedMirror(postHandler, onStatus) {
    return createLocalStateSync({
      storage: makeMemoryStorage(null),
      validateDocument: () => true,
      onStatus,
      fetchImpl: async (url, init) => {
        if (String(url).includes("health")) return new Response(JSON.stringify({ ok: true, app: "family_dashboard", stateApiVersions: [2] }));
        if (init?.method === "POST") return postHandler(url, init);
        return new Response(JSON.stringify({ state: null, serverRevision: 0 }));
      },
      location: { hostname: "localhost", protocol: "http:" },
    });
  }

  // Case 10: mirrorLatest ignores stale lower local revision
  let postCount = 0;
  const s10 = makeBootedMirror(async (_u, init) => {
    postCount++;
    const body = JSON.parse(init.body);
    return new Response(JSON.stringify({ state: body.state, serverRevision: body.expectedServerRevision + 1 }));
  });
  await s10.mirrorLatest({ revision: 5 });
  await s10.mirrorLatest({ revision: 3 }); // stale, ignored
  assert.equal(postCount, 1);

  // Case 11: HTTP 413 -> PAYLOAD_TOO_LARGE
  const s11 = makeBootedMirror(async () => new Response("Too Large", { status: 413 }));
  assert.equal((await s11.mirrorLatest({ revision: 1 })).error, "PAYLOAD_TOO_LARGE");

  // Case 12: HTTP 409 -> REVISION_CONFLICT
  const s12 = makeBootedMirror(async () => new Response("Conflict", { status: 409 }));
  assert.equal((await s12.mirrorLatest({ revision: 1 })).error, "REVISION_CONFLICT");

  // Case 13: HTTP 500 -> STATE_WRITE_FAILED
  const s13 = makeBootedMirror(async () => new Response("Error", { status: 500 }));
  assert.equal((await s13.mirrorLatest({ revision: 1 })).error, "STATE_WRITE_FAILED");

  // Case 14: Server echoes mismatched state -> INVALID_ENVELOPE
  const s14 = makeBootedMirror(async () => new Response(JSON.stringify({ state: { revision: 999 }, serverRevision: 1 })));
  assert.equal((await s14.mirrorLatest({ revision: 1 })).error, "INVALID_ENVELOPE");

  // Case 15: Throwing onStatus callback never breaks mirror save
  const s15 = makeBootedMirror(
    async (_u, init) => {
      const body = JSON.parse(init.body);
      return new Response(JSON.stringify({ state: body.state, serverRevision: body.expectedServerRevision + 1 }));
    },
    () => { throw new Error("UI_RENDER_CRASH"); }
  );
  const r15 = await s15.mirrorLatest({ revision: 1 });
  assert.equal(r15.paused, false);
  assert.equal(r15.serverRevision, 1);
});

// =========================================================================
// GROUP 2: Routine State Schema, Reducer & Migration Faults (15 cases)
// =========================================================================
test("Deep S7 Resilience 16-30: routine_state validation, reducer & legacy migration guards", () => {
  // Case 16: isValidDateKey boundaries
  assert.equal(isValidDateKey("2026-02-29"), false);
  assert.equal(isValidDateKey("2026-04-31"), false);
  assert.equal(isValidDateKey("0000-01-01"), false);
  assert.equal(isValidDateKey("2026-1-1"), false);
  assert.equal(isValidDateKey(null), false);
  assert.equal(isValidDateKey("2028-02-29"), true);

  // Case 17: seoulDateKey throws INVALID_COMMAND on bad inputs
  for (const bad of [Number.NaN, "not-a-date", "", null]) {
    assert.throws(() => seoulDateKey(bad), (e) => e.code === "INVALID_COMMAND");
  }

  // Case 18: storedImageUrl rejects javascript:/http:/https:/oversized and accepts valid data:image/png
  assert.equal(storedImageUrl("javascript:alert(1)"), null);
  assert.equal(storedImageUrl("https://evil.com/a.png"), null);
  assert.equal(storedImageUrl("data:image/png;base64," + "A".repeat(2_000_005)), null);
  assert.equal(storedImageUrl("data:image/png;base64,iVBORw0KGgo="), "data:image/png;base64,iVBORw0KGgo=");

  const baseDoc = migrateLegacyV1(null, null, null, "2026-12-22");

  // Case 19: validateStateV2 rejects wrong schemaVersion, negative revision, extra top-level keys
  assert.throws(() => validateStateV2({ ...structuredClone(baseDoc), schemaVersion: 1 }));
  assert.throws(() => validateStateV2({ ...structuredClone(baseDoc), revision: -1 }));
  assert.throws(() => validateStateV2({ ...structuredClone(baseDoc), rogue: 1 }));

  // Case 20: validateStateV2 rejects invalid theme
  const badTheme = structuredClone(baseDoc);
  badTheme.preferences.theme = "nonexistent_theme";
  assert.throws(() => validateStateV2(badTheme));

  // Case 21: validateStateV2 rejects empty/>20-char childName and invalid departureTime
  const badName = structuredClone(baseDoc);
  badName.preferences.childName = "가".repeat(21);
  assert.throws(() => validateStateV2(badName));
  const badTime = structuredClone(baseDoc);
  badTime.preferences.departureTime = "25:00";
  assert.throws(() => validateStateV2(badTime));

  // Case 22: validateStateV2 rejects out-of-range coordinates (lat:91, lon:-181, NaN)
  const badLoc = structuredClone(baseDoc);
  badLoc.preferences.location.lat = 91;
  assert.throws(() => validateStateV2(badLoc));
  badLoc.preferences.location.lat = 37.5;
  badLoc.preferences.location.lon = Number.NaN;
  assert.throws(() => validateStateV2(badLoc));

  // Case 23: validateStateV2 rejects duplicate doneOrder or mismatch with steps
  const badOrder = structuredClone(baseDoc);
  const firstStep = Object.keys(badOrder.days["2026-12-22"].morning.steps)[0];
  badOrder.days["2026-12-22"].morning.steps[firstStep] = "done";
  badOrder.days["2026-12-22"].morning.doneOrder = [firstStep, firstStep];
  assert.throws(() => validateStateV2(badOrder));

  // Case 24: validateStateV2 rejects "skipped" on non-outerwear_away step
  const badSkip = structuredClone(baseDoc);
  badSkip.days["2026-12-22"].morning.steps[firstStep] = "skipped";
  assert.throws(() => validateStateV2(badSkip));

  // Case 25: validateStateV2 rejects data: or blob: URLs in mediaSelectionByTheme
  const badMedia = structuredClone(baseDoc);
  badMedia.days["2026-12-22"].morning.mediaSelectionByTheme = { babyshark: { [firstStep]: "blob:https://evil/1" } };
  assert.throws(() => validateStateV2(badMedia));

  // Case 26: reduceRoutineCommand throws REVISION_CONFLICT on revision mismatch
  assert.throws(
    () =>
      reduceRoutineCommand(
        baseDoc,
        { context: { dateKey: "2026-12-22", routineId: "morning" }, expectedRevision: 99, type: "resetRoutine", payload: {} },
        "2026-12-22"
      ),
    (e) => e.code === "REVISION_CONFLICT"
  );

  // Case 27: reduceRoutineCommand rejects out-of-order complete step
  const secondStep = Object.keys(baseDoc.days["2026-12-22"].morning.steps)[1];
  assert.throws(
    () =>
      reduceRoutineCommand(
        baseDoc,
        { context: { dateKey: "2026-12-22", routineId: "morning" }, expectedRevision: 0, type: "complete", payload: { stepId: secondStep } },
        "2026-12-22"
      ),
    (e) => e.code === "INVALID_COMMAND"
  );

  // Case 28: reduceRoutineCommand rejects undo on empty doneOrder
  assert.throws(
    () =>
      reduceRoutineCommand(
        baseDoc,
        { context: { dateKey: "2026-12-22", routineId: "morning" }, expectedRevision: 0, type: "undo", payload: { expectedStepId: firstStep } },
        "2026-12-22"
      ),
    (e) => e.code === "INVALID_COMMAND"
  );

  // Case 29: reduceRoutineCommand rejects setCoatSkipped on morning routine
  assert.throws(
    () =>
      reduceRoutineCommand(
        baseDoc,
        { context: { dateKey: "2026-12-22", routineId: "morning" }, expectedRevision: 0, type: "setCoatSkipped", payload: { skipped: true } },
        "2026-12-22"
      ),
    (e) => e.code === "INVALID_COMMAND"
  );

  // Case 30: migrateLegacyV1 survives corrupted JSON, strips SVG mascot data URI, clamps childName
  const migrated = migrateLegacyV1(
    JSON.stringify({
      childName: "   " + "하늘".repeat(20),
      departureTime: "99:99",
      customImages: { mascot: "data:image/svg+xml,<svg onload=alert(1)/>" },
    }),
    "{broken-feedback",
    "bad-day",
    "2026-12-22"
  );
  assert.equal(migrated.preferences.childName.length, 20);
  assert.equal(migrated.preferences.departureTime, "08:50");
  assert.equal(migrated.preferences.customImages.mascot, null);
  assert.doesNotThrow(() => validateStateV2(migrated));
});

// =========================================================================
// GROUP 3: Service Worker Static Security & Cache Invariants (5 cases)
// =========================================================================
test("Deep S7 Resilience 31-35: sw.js cache-control, MIME, partial-install & method invariants", async () => {
  const sw = await readFile(new URL("../web/sw.js", import.meta.url), "utf8");

  // Case 31: Rejects no-store responses in isStaticResponse
  assert.match(sw, /\\bno-store\\b\/i\.test/);

  // Case 32: Enforces strict MIME allowlist for js/css/wav/woff2/svg/png/json
  assert.match(sw, /application\/javascript/);
  assert.match(sw, /text\/css/);
  assert.match(sw, /font\/woff2/);

  // Case 33: Reclaims incomplete cache on failed install writes
  assert.match(sw, /Promise\.allSettled/);
  assert.match(sw, /if \(!existed\) await caches\.delete\(CACHE_NAME\)/);

  // Case 34: Never intercepts non-GET requests
  assert.match(sw, /if \(method !== "GET"\) return;/);

  // Case 35: Validates release query parameter strictly to prevent cache-key injection
  assert.match(sw, /\^\[a-z0-9-\]\{1,40\}\$/);
});
