/** Optional local HTTP mirror. No state-store imports or implicit resets.
 * Inject storage.readDocument/readMirrorMetadata/writeMirrorMetadata and
 * support an atomic synchronous updater in writeMirrorMetadata(metaOrUpdater).
 * restoreInitial({state, initializationToken, expectedRevision:0}). The latter
 * must check ownership + revision atomically and return {restored, document}.
 * validateDocument throws (or returns false) on invalid StateV2. An optional
 * migrateLegacyState(raw) returns StateV2 through the existing v1 migration.
 * Import this module as ./local_state_sync.js?release=v43.
 */

export function isLocalServerHost(hostname) {
  if (typeof hostname !== "string") return false;
  if (hostname === "localhost" || hostname === "127.0.0.1") return true;
  const parts = hostname.split(".");
  if (parts?.length !== 4 || !parts.every(part => /^\d{1,3}$/.test(part) && Number(part) <= 255)) return false;
  const [a, b] = parts.map(Number);
  return a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31);
}

const revision = (value) => Number.isSafeInteger(value) && value >= 0;
const object = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const clone = (value) => structuredClone(value);
const sameJSON = (a, b) => a === b || (object(a) && object(b)
  && Object.keys(a).length === Object.keys(b).length
  && Object.keys(a).every((key) => Object.hasOwn(b, key) && sameJSON(a[key], b[key])))
  || (Array.isArray(a) && Array.isArray(b) && a.length === b.length
    && a.every((value, index) => sameJSON(value, b[index])));

const defaultRandomHex = () => Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),
  (byte) => byte.toString(16).padStart(2, "0")).join("");

export function createLocalStateSync({
  storage, validateDocument, migrateLegacyState,
  fetchImpl = globalThis.fetch?.bind(globalThis), location = globalThis.location,
  onStatus = () => {}, requestTimeoutMs = 10000,
  randomHex = defaultRandomHex, setTimer = setTimeout, clearTimer = clearTimeout,
}) {
  let status = { available: false, paused: false, serverRevision: null, error: null };
  let bootPromise = null;
  let flight = null;
  let latest = null;
  let metadata = null;
  let latestLocalRevision = -1;
  let resumePromise = null;
  let resuming = false;

  const getStatus = () => ({ ...status });
  function publish(patch) {
    status = { ...status, ...patch };
    // UI reporting cannot turn a successfully saved mirror into a failed write.
    try { onStatus(getStatus()); } catch { /* The caller owns its rendering. */ }
    return getStatus();
  }
  function validate(state) {
    if (typeof validateDocument !== "function" || validateDocument(state) === false) {
      throw new Error("INVALID_STATE");
    }
    return state;
  }
  function envelope(value) {
    if (!object(value) || Object.keys(value).length !== 2
      || !Object.hasOwn(value, "state") || !revision(value.serverRevision)
      || (value.state === null) !== (value.serverRevision === 0)) {
      throw new Error("INVALID_ENVELOPE");
    }
    if (value.state !== null) validate(value.state);
    return value;
  }
  const validMeta = (value) => object(value) && typeof value.paused === "boolean"
    && revision(value.serverRevision) && (value.reason === null || typeof value.reason === "string");
  async function saveMeta(paused, serverRevision, reason = null, expected = undefined, operationId = null) {
    const next = { paused, serverRevision, reason, ...(operationId ? { operationId } : {}) };
    await storage.writeMirrorMetadata(expected === undefined ? clone(next) : (previous) => {
      if (!sameJSON(previous, expected)) {
        throw Object.assign(new Error("REVISION_CONFLICT"), { code: "REVISION_CONFLICT" });
      }
      return clone(next);
    });
    metadata = next;
  }
  async function pause(error) {
    latest = null;
    publish({ paused: true, error });
    try { await saveMeta(true, status.serverRevision ?? 0, error); }
    catch { publish({ error: "MIRROR_METADATA_WRITE_FAILED" }); }
    return getStatus();
  }
  async function request(path, options = {}) {
    const controller = new AbortController();
    let timer;
    const timeout = new Promise((resolve, reject) => {
      timer = setTimer(() => {
        reject(new Error("MIRROR_UNAVAILABLE"));
        controller.abort();
      }, Number.isFinite(requestTimeoutMs) && requestTimeoutMs > 0 ? requestTimeoutMs : 10000);
    });
    try {
      // Include JSON decoding in the deadline. A response header alone does not
      // settle the write; a late completion must never clear the persisted pause.
      return await Promise.race([timeout, (async () => {
        const response = await fetchImpl(path, {
          cache: "no-store", credentials: "same-origin", redirect: "error", ...options,
          signal: controller.signal,
        });
        if (!response.ok) {
          const code = { 400: "INVALID_STATE", 409: "REVISION_CONFLICT",
            413: "PAYLOAD_TOO_LARGE", 500: "STATE_WRITE_FAILED" }[response.status];
          throw new Error(code || "SERVER_UNAVAILABLE");
        }
        return response.json();
      })()]);
    } finally {
      clearTimer(timer);
    }
  }

  function bootstrapLocalMirror({ eligibleForRestore = false, initializationToken = null } = {}) {
    if (bootPromise) return bootPromise;
    bootPromise = (async () => {
      let restored = false;
      let document = null;
      if (!isLocalServerHost(location?.hostname) || !["http:", "https:"].includes(location?.protocol)) {
        return { ...getStatus(), restored, document };
      }
      try {
        metadata = await storage.readMirrorMetadata();
        const initialMetadata = clone(metadata);
        const hadMetadata = validMeta(metadata);
        if (hadMetadata) publish({ paused: metadata.paused, serverRevision: metadata.serverRevision,
          error: metadata.reason });
        const health = await request("./api/health");
        if (health?.ok !== true || health.app !== "family_dashboard"
          || !Array.isArray(health.stateApiVersions) || !health.stateApiVersions.includes(2)) {
          return { ...publish({ available: false }), restored, document };
        }
        publish({ available: true });
        const remote = envelope(await request("./api/v2/state"));
        if ((hadMetadata && (metadata.paused || metadata.serverRevision !== remote.serverRevision))
          || (metadata !== null && !hadMetadata)) {
          await pause(metadata?.paused ? (metadata.reason || "REVISION_CONFLICT") : "REVISION_CONFLICT");
          return { ...getStatus(), restored, document };
        }
        let candidate = remote.state;
        if (eligibleForRestore && initializationToken && candidate === null
          && health.legacyStateAvailable === true && typeof migrateLegacyState === "function") {
          candidate = validate(await migrateLegacyState(await request("./api/state")));
        }
        if (eligibleForRestore && initializationToken && candidate !== null) {
          const result = await storage.restoreInitial({ state: clone(candidate), initializationToken,
            expectedRevision: 0 });
          restored = result?.restored === true;
          if (restored) document = result.document;
        }
        if (!hadMetadata && remote.serverRevision !== 0 && !restored) {
          await pause("MISSING_BASELINE");
          return { ...getStatus(), restored, document };
        }
        await saveMeta(false, remote.serverRevision, null, initialMetadata);
        publish({ serverRevision: remote.serverRevision, paused: false, error: null });
      } catch (error) {
        await pause(["INVALID_ENVELOPE", "REVISION_CONFLICT"].includes(error?.message)
          ? error.message : "MIRROR_UNAVAILABLE");
      }
      return { ...getStatus(), restored, document };
    })();
    return bootPromise;
  }

  async function drain() {
    await bootstrapLocalMirror();
    while (latest && status.available && !status.paused && !resuming) {
      const document = latest;
      latest = null;
      try {
        validate(document);
        const persisted = await storage.readMirrorMetadata();
        if (!validMeta(persisted) || persisted.paused || persisted.serverRevision !== status.serverRevision) {
          return await pause(persisted?.reason || "REVISION_CONFLICT");
        }
        // Persist uncertainty before sending. A closed tab must not silently resume
        // after the server accepted a write whose response the tab never received.
        const operationId = randomHex();
        await saveMeta(true, status.serverRevision, "SYNC_IN_FLIGHT", persisted, operationId);
        const reservation = clone(metadata);
        const remote = envelope(await request("./api/v2/state", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expectedServerRevision: status.serverRevision, state: document }),
        }));
        if (remote.serverRevision !== status.serverRevision + 1 || !sameJSON(remote.state, document)) {
          throw new Error("INVALID_ENVELOPE");
        }
        await saveMeta(false, remote.serverRevision, null, reservation);
        publish({ serverRevision: remote.serverRevision, error: null });
      } catch (error) {
        return await pause(["INVALID_STATE", "REVISION_CONFLICT", "PAYLOAD_TOO_LARGE",
          "STATE_WRITE_FAILED", "INVALID_ENVELOPE"].includes(error?.message)
          ? error.message : "MIRROR_UNAVAILABLE");
      }
    }
    return getStatus();
  }

  function mirrorLatest(document) {
    if (revision(document?.revision) && document.revision <= latestLocalRevision) {
      return resumePromise || flight || Promise.resolve(getStatus());
    }
    latest = clone(document);
    if (revision(document?.revision)) latestLocalRevision = document.revision;
    if (resuming) return resumePromise;
    return startDrain();
  }

  function startDrain() {
    if (!flight) flight = drain().finally(() => {
      flight = null;
      if (latest && status.available && !status.paused && !resuming) {
        return startDrain();
      }
    });
    return flight;
  }

  function syncNow() {
    if (resumePromise) return resumePromise;
    resuming = true;
    resumePromise = (async () => {
      await bootstrapLocalMirror();
      if (flight) await flight;
      if (!status.available && isLocalServerHost(location?.hostname)) {
        // Explicit recovery may recheck capability, never restoration eligibility.
        bootPromise = null;
        await bootstrapLocalMirror();
      }
      if (!status.available) return getStatus();
      try {
        const baseline = await storage.readMirrorMetadata();
        const remote = envelope(await request("./api/v2/state"));
        const current = validate(await storage.readDocument());
        // Only this explicit parent action may replace the saved baseline/pause.
        await saveMeta(false, remote.serverRevision, null, baseline);
        publish({ paused: false, serverRevision: remote.serverRevision, error: null });
        latest = null;
        latestLocalRevision = current.revision - 1;
        resuming = false;
        return await mirrorLatest(current);
      } catch (error) {
        return await pause(["INVALID_ENVELOPE", "REVISION_CONFLICT"].includes(error?.message)
          ? error.message : "MIRROR_UNAVAILABLE");
      }
    })().finally(() => { resuming = false; resumePromise = null; });
    return resumePromise;
  }

  return { bootstrapLocalMirror, mirrorLatest, syncNow, getStatus };
}
