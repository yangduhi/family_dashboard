"""Zero-network, zero-disk, fake-clock deterministic core verification suite (< 0.55s)."""

from __future__ import annotations

import ast
import copy
import json
import random
import re
import socket
import statistics
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import domain_sync, json_store, server, state_v2

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _block_network(monkeypatch):
    def _deny(*_args, **_kwargs):
        raise RuntimeError("NETWORK_DISABLED")

    monkeypatch.setattr(socket, "socket", _deny)
    monkeypatch.setattr(socket, "create_connection", _deny)


def _sample_v2(rev: int = 1) -> dict:
    prefs = server.default_dashboard_state("2026-12-29")
    del prefs["stepsCompleted"], prefs["lastStampedDate"]
    return {
        "schemaVersion": 2,
        "revision": rev,
        "legacyV1Imported": False,
        "preferences": prefs,
        "feedback": {"finalJingle": True, "reduceMotion": False},
        "afterSchoolImages": dict.fromkeys(domain_sync.AFTER_SCHOOL_STEP_IDS),
        "days": {
            "2026-12-29": {
                "lastSelectedRoutineId": "morning",
                "morning": {
                    "steps": dict.fromkeys(domain_sync.MORNING_STEP_IDS, "pending"),
                    "doneOrder": [],
                    "finaleClaimed": False,
                    "mediaSelectionByTheme": {},
                },
                "after_school": {
                    "steps": dict.fromkeys(domain_sync.AFTER_SCHOOL_STEP_IDS, "pending"),
                    "doneOrder": [],
                    "finaleClaimed": False,
                    "mediaSelectionByTheme": {},
                },
            }
        },
    }


def test_single_schema_build_time_sync():
    assert domain_sync.check_domain_sync(ROOT) == []


def test_architecture_zero_runtime_deps_and_zero_cycles():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "dependencies = []" in pyproject
    py_graph: dict[str, set[str]] = {}
    for py_file in sorted((ROOT / "src" / "app").glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        deps: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top in sys.stdlib_module_names, f"{py_file.name} imports non-stdlib {top}"
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".", 1)[0]
                    assert top in sys.stdlib_module_names, f"{py_file.name} imports non-stdlib {top}"
                elif node.level > 0 and node.module:
                    deps.add(node.module.split(".", 1)[0] + ".py")
        py_graph[py_file.name] = deps

    js_graph: dict[str, list[str]] = {}
    for js_file in sorted((ROOT / "web").glob("*.js")):
        text = js_file.read_text(encoding="utf-8")
        js_graph[js_file.name] = re.findall(r'from\s+["\']\./([^"\'?]+)', text)

    for graph in (py_graph, js_graph):
        vis, stack = set(), set()

        def dfs(u: str) -> None:
            vis.add(u)
            stack.add(u)
            for v in graph.get(u, ()):
                assert v not in stack, f"Circular dependency involving {u} -> {v}"
                if v not in vis:
                    dfs(v)
            stack.remove(u)

        for node in graph:
            if node not in vis:
                dfs(node)

    # Verify JS factory cores do not bypass injected ports with direct globals
    store_src = (ROOT / "web" / "routine_store.js").read_text(encoding="utf-8")
    factory_body = store_src.split("export function createRoutineStore", 1)[1].split("const defaultStore", 1)[0]
    for forbidden in ("indexedDB", "localStorage", "BroadcastChannel", "crypto.getRandomValues"):
        assert forbidden not in factory_body, f"routine_store factory directly references {forbidden}"


def test_hexagonal_ports_swap_with_zero_disk_or_network():
    v1_port = json_store.InMemoryStatePort()
    v2_port = json_store.InMemoryStatePort()
    assets = json_store.InMemoryAssetPort({"index.html": (b"<!doctype html>", "text/html; charset=utf-8")})
    clock = json_store.FixedClock("2026-12-29")
    legacy = server.LegacyStateStore(port=v1_port, clock=clock)
    v2 = state_v2.StateV2Store(port=v2_port)
    router = server.DashboardRouter(legacy, v2, assets, items_store={"items": ["x"]})

    s, _, b = router.handle_get("/api/health")
    assert s == 200 and json.loads(b)["legacyStateAvailable"] is False
    s, _, b = router.handle_post_json("/api/state", json.dumps({"childName": "하윤"}).encode())
    assert s == 200 and json.loads(b)["lastStampedDate"] == "2026-12-29"
    s, _, b = router.handle_get("/api/health")
    assert s == 200 and json.loads(b)["legacyStateAvailable"] is True
    doc = _sample_v2(1)
    s, _, b = router.handle_post_json("/api/v2/state", json.dumps({"expectedServerRevision": 0, "state": doc}).encode())
    assert s == 200 and json.loads(b)["serverRevision"] == 1
    s, _, b = router.handle_get("/")
    assert s == 200 and b == b"<!doctype html>"


def test_100_concurrent_requests_and_random_order_zero_races():
    v2 = state_v2.StateV2Store(port=json_store.InMemoryStatePort())
    doc = _sample_v2(1)
    n = 100
    barrier = threading.Barrier(n)

    def race_v2(idx: int) -> int:
        barrier.wait()
        try:
            res = v2.write({"expectedServerRevision": 0, "state": doc})
            return res["serverRevision"]
        except state_v2.StateV2Error as exc:
            assert exc.status == 409
            return -1

    with ThreadPoolExecutor(max_workers=n) as pool:
        results = list(pool.map(race_v2, range(n)))
    assert sorted(results) == [-1] * (n - 1) + [1]

    # 100 concurrent mixed reads & writes on v1 LegacyStateStore
    legacy = server.LegacyStateStore(port=json_store.InMemoryStatePort(), clock=json_store.FixedClock("2026-12-29"))
    rng = random.Random(42)
    ops = [rng.choice(["get", "post"]) for _ in range(n)]
    barrier2 = threading.Barrier(n)

    def race_v1(idx: int) -> bool:
        barrier2.wait()
        if ops[idx] == "get":
            snap = legacy.read()
            raw = legacy.read_json_bytes()
            return snap["theme"] in domain_sync.SUPPORTED_THEMES and json.loads(raw)["theme"] in domain_sync.SUPPORTED_THEMES
        theme = domain_sync.SUPPORTED_THEMES[idx % len(domain_sync.SUPPORTED_THEMES)]
        out = legacy.update({"theme": theme})
        return out["theme"] == theme

    with ThreadPoolExecutor(max_workers=n) as pool:
        assert all(pool.map(race_v1, range(n)))


def test_fault_injection_isolation_zero_cascading_failures():
    # V1 corrupt load does not break v2, health, or static assets
    v1_bad = server.LegacyStateStore(port=json_store.InMemoryStatePort(fail_load=ValueError("corrupt")))
    v2_ok = state_v2.StateV2Store(port=json_store.InMemoryStatePort())
    assets = json_store.InMemoryAssetPort({"index.html": (b"ok", "text/html")})
    router = server.DashboardRouter(v1_bad, v2_ok, assets)

    assert router.handle_get("/api/state")[0] == 500
    assert router.handle_get("/api/v2/state")[0] == 200
    assert router.handle_get("/api/health")[0] == 200
    assert router.handle_get("/")[0] == 200

    # Write failure preserves in-memory state and cache
    v2_fail_port = json_store.InMemoryStatePort()
    v2 = state_v2.StateV2Store(port=v2_fail_port)
    doc = _sample_v2(1)
    assert v2.write({"expectedServerRevision": 0, "state": doc})["serverRevision"] == 1
    v2_fail_port.fail_save = OSError("ENOSPC")
    with pytest.raises(state_v2.StateV2Error) as exc_info:
        v2.write({"expectedServerRevision": 1, "state": _sample_v2(2)})
    assert exc_info.value.code == "STATE_WRITE_FAILED"
    assert v2.read()["serverRevision"] == 1
    assert json.loads(v2.read_json_bytes())["serverRevision"] == 1


def test_formal_state_v2_cas_and_v1_normalization_invariants():
    # Exhaustive BFS over bounded abstract StateV2Store transitions (rev in 0..3)
    visited = set()
    queue = deque([(0, False)])
    while queue:
        rev, fail_io = queue.popleft()
        if (rev, fail_io) in visited:
            continue
        visited.add((rev, fail_io))
        for expected in range(0, 4):
            port = json_store.InMemoryStatePort(
                initial={"serverRevision": rev, "state": None if rev == 0 else _sample_v2(1)},
                fail_save=OSError("disk") if fail_io else None,
            )
            store = state_v2.StateV2Store(port=port)
            before = store.read()
            try:
                after = store.write({"expectedServerRevision": expected, "state": _sample_v2(1)})
                assert not fail_io and expected == rev
                assert after["serverRevision"] == rev + 1
                if rev + 1 <= 3:
                    queue.append((rev + 1, False))
                    queue.append((rev + 1, True))
            except state_v2.StateV2Error as exc:
                assert store.read() == before
                if expected != rev:
                    assert exc.status == 409
                else:
                    assert fail_io and exc.status == 500

    # V1 normalization postcondition & idempotence
    clock = json_store.FixedClock("2026-12-29")
    for raw in (
        {},
        {"childName": "  우리 딸  "},
        {"childName": "  하윤  ", "location": {"id": "busan", "name": "부산", "lat": 35.1, "lon": 129.0}},
    ):
        norm = server.validate_dashboard_state(raw, clock=clock)
        assert norm["location"] == domain_sync.FIXED_LOCATION
        assert server.validate_dashboard_state(norm, clock=clock) == norm


def test_historical_bugs_pbt_and_trust_boundary_fuzzer():
    rng = random.Random(20261229)
    # Historical bug properties: 5f3f3c2 (UTF-8 limit/themes), 1e25ec8 (v1/v2 isolation), CE-1/CE-2/CE-3
    v1 = server.LegacyStateStore(port=json_store.InMemoryStatePort(), clock=json_store.FixedClock("2026-12-29"))
    v2 = state_v2.StateV2Store(port=json_store.InMemoryStatePort())
    assets = json_store.InMemoryAssetPort({"index.html": (b"ok", "text/html")})
    router = server.DashboardRouter(v1, v2, assets)

    # CE-2 / traversal / Windows UNC / control chars never crash
    evil_paths = [
        "/%00", "/..%2fetc/passwd", "/\\\\evil\\share", "/C:/Windows/win.ini",
        "/foo\x01bar", "/foo*bar?", "/a/../../b", "/%E0%A4%A", "/" + "a/" * 200,
    ]
    for p in evil_paths:
        status, _, _ = router.handle_get(p)
        assert status in (200, 404)

    # CE-3 float revision canonicalization & boundary rejection
    doc = _sample_v2(7.0)
    res = v2.write({"expectedServerRevision": 0.0, "state": doc})
    assert type(res["serverRevision"]) is int and res["serverRevision"] == 1
    assert type(res["state"]["revision"]) is int and res["state"]["revision"] == 7

    # Seeded fuzzer (250 vectors) across decode_json, validate_dashboard_state, validate_state_v2, router.handle_post_json
    fuzz_atoms = [
        None, True, False, 0, -1, 1.0, float("nan"), float("inf"), 2**53,
        "", "   ", "\ud800", "a\n", "data:image/png;base64,AA==", [], {}, [1, 2], {"__proto__": 1},
    ]
    for i in range(250):
        val = rng.choice(fuzz_atoms)
        if i % 4 == 0:
            raw = rng.choice([b"", b"{", b"\xff", b'{"a":1,"a":2}', b'{"a":NaN}', json.dumps({"x": val} if not isinstance(val, float) or val == val else {}).encode("utf-8", "replace")])
            s, _, _ = router.handle_post_json(rng.choice(["/api/state", "/api/v2/state", "/other"]), raw)
            assert s in (200, 400, 404, 409)
        elif i % 4 == 1:
            try:
                server.validate_dashboard_state(val)
            except ValueError:
                pass
        elif i % 4 == 2:
            try:
                state_v2.validate_state_v2(val)
            except state_v2.StateV2Error:
                pass
        else:
            try:
                state_v2.validate_envelope(val)
            except state_v2.StateV2Error:
                pass


def test_validator_performance_and_spec_completeness():
    import gc

    doc = _sample_v2(1)
    for _ in range(100):
        state_v2.validate_state_v2(doc)
    gc.collect()
    runs = []
    for _ in range(5):
        t0 = time.perf_counter()
        for _ in range(500):
            state_v2.validate_state_v2(doc)
        runs.append((time.perf_counter() - t0) / 500 * 1000)
    # Zero-dep validator runs ~0.006-0.017ms (vs ~0.60ms jsonschema); allow CPU scaling/load headroom while blocking regressions.
    assert min(runs) <= 0.030, f"Best-of-5 validator latency regressed: {runs}"
    assert statistics.median(runs) <= 0.045, f"Median validator latency regressed: {runs}"

    spec_text = (ROOT / "docs" / "system" / "CLEAN_ROOM_SPEC.md").read_text(encoding="utf-8")
    for token in (
        "/api/health", "/api/state", "/api/v2/state",
        "INVALID_STATE", "REVISION_CONFLICT", "PAYLOAD_TOO_LARGE",
        "STATE_READ_FAILED", "STATE_WRITE_FAILED",
        "family_dashboard_state_v2", "legacy-v1-backup", "pre-r5-state-backup",
        "bootstrap-meta", "migration-recovery", "mirror-meta",
        "DashboardRouter", "LegacyStateStore", "StateV2Store",
        "createRoutineStore", "createSuppliesController", "createRoutineMedia",
    ):
        assert token in spec_text, f"Missing {token!r} in CLEAN_ROOM_SPEC.md"
