"""Synthetic local-only coverage for T06 HTTP mirrors and browser orchestration."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from app import json_store, state_v2
from app.server import build_parser, default_dashboard_state, default_state_v2_file, start_server

ROOT = Path(__file__).resolve().parents[1]
AFTER = ("shoes_away", "outerwear_away", "bag_away", "wash_hands")
THEMES = ("babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot")
IMAGE = "data:image/png;base64,AA=="
OPENER = build_opener(ProxyHandler({}))


@pytest.fixture
def document():
    preferences = default_dashboard_state("2028-02-29")
    del preferences["stepsCompleted"], preferences["lastStampedDate"]
    def run(steps):
        return {"steps": dict.fromkeys(steps, "pending"), "doneOrder": [],
                "finaleClaimed": False, "mediaSelectionByTheme": {}}
    return {
        "schemaVersion": 2, "revision": 7, "legacyV1Imported": True,
        "preferences": preferences, "feedback": {"finalJingle": True, "reduceMotion": False},
        "afterSchoolImages": dict.fromkeys(AFTER),
        "days": {"2028-02-29": {"lastSelectedRoutineId": "after_school",
                              "morning": run(("step1", "step2", "step3", "step4")),
                              "after_school": run(AFTER)}},
    }


@contextmanager
def serving(tmp_path, **kwargs):
    server = start_server(ROOT / "web", state_file=tmp_path / "v1.json",
                          state_v2_file=tmp_path / "v2.json", **kwargs)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.025}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def call(base, path="/api/v2/state", payload=None, raw=None):
    data = raw if raw is not None else (
        json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None)
    request = Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        response = OPENER.open(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.loads(response.read())


def test_health_paths_and_cli(tmp_path):
    assert default_state_v2_file(tmp_path) == tmp_path / ".local/dashboard_state_v2.json"
    assert build_parser().parse_args(["--state-v2-file", "mirror.json"]).state_v2_file == "mirror.json"
    with pytest.raises(ValueError, match="distinct"):
        start_server(ROOT / "web", state_file=tmp_path / "same", state_v2_file=tmp_path / "same")
    with serving(tmp_path) as base:
        health = call(base, "/api/health")[1]
        assert health["stateApiVersions"] == [1, 2]
        assert health["legacyStateAvailable"] is False
        assert call(base) == (200, {"serverRevision": 0, "state": None})
        assert call(base, "/api/state", {"childName": "합성 테스트", "theme": "pororo"})[0] == 200
        assert call(base, "/api/health")[1]["legacyStateAvailable"] is True
    with serving(tmp_path) as base:
        assert call(base, "/api/health")[1]["legacyStateAvailable"] is True


@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("themed", [False, True])
def test_roundtrip_restart_v1_coexistence(tmp_path, document, split, themed):
    document["afterSchoolImages"] = dict.fromkeys(AFTER, IMAGE)
    if themed:
        document["afterSchoolImagesByTheme"] = {
            theme: {step: f"data:image/png,{theme}_{step}" for step in AFTER} for theme in THEMES}
    if split:
        document["afterSchoolSettings"] = {
            key: copy.deepcopy(document["preferences"][key])
            for key in ("theme", "childName", "soundEnabled", "ttsEnabled", "customImages")}
        document["afterSchoolSettings"]["customImages"] = {"mascot_pororo": IMAGE}
        document["afterSchoolSettings"].update(theme="pororo", soundEnabled=False,
                                               feedback={"finalJingle": False, "reduceMotion": True})
    expected = {"serverRevision": 1, "state": document}
    with serving(tmp_path) as base:
        before_v1 = call(base, "/api/state")
        assert call(base, payload={"expectedServerRevision": 0, "state": document}) == (200, expected)
        assert call(base) == (200, expected)
        assert call(base, "/api/state") == before_v1
        for patch in (document, {"afterSchoolImages": {}}, {"schemaVersion": 2}):
            assert call(base, "/api/state", patch)[0] == 400
    assert json.loads((tmp_path / "v2.json").read_text(encoding="utf-8")) == expected
    with serving(tmp_path) as base:
        assert call(base) == (200, expected)
        next_document = {**document, "revision": 45}
        assert call(base, payload={"expectedServerRevision": 1, "state": next_document}) == (
            200, {"serverRevision": 2, "state": next_document})


@pytest.mark.parametrize("bad", [None, [], {}, {"state": {}}, {"expectedServerRevision": 0},
                                   {"expectedServerRevision": True, "state": {}},
                                   {"expectedServerRevision": -1, "state": {}},
                                   {"expectedServerRevision": 2**53, "state": {}},
                                   {"expectedServerRevision": 0, "state": {}, "extra": True}])
def test_invalid_envelopes_leave_state_unchanged(tmp_path, bad):
    with serving(tmp_path) as base:
        assert call(base, raw=json.dumps(bad).encode()) == (400, {"ok": False, "error": "INVALID_STATE"})
        assert call(base) == (200, {"serverRevision": 0, "state": None})
    assert not (tmp_path / "v2.json").exists()


@pytest.mark.parametrize("raw", [b"{", b"\xff", b"", b'{"expectedServerRevision":0,"state":NaN}'])
def test_invalid_json_is_sanitized(tmp_path, raw):
    with serving(tmp_path) as base:
        assert call(base, raw=raw) == (400, {"ok": False, "error": "INVALID_STATE"})


def test_conflict_serialized_and_utf8_body_limit(tmp_path, document):
    with serving(tmp_path) as base:
        request = {"expectedServerRevision": 0, "state": document}
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: call(base, payload=request), range(2)))
        assert sorted(result[0] for result in results) == [200, 409]
        assert next(result[1] for result in results if result[0] == 409) == {
            "ok": False, "error": "REVISION_CONFLICT"}
        before = call(base)
        # Valid JSON at the exact limit is accepted; the limit measures UTF-8 bytes.
        request["expectedServerRevision"] = 1
        raw = json.dumps(request, ensure_ascii=False).encode()
        assert call(base, raw=raw + b" " * (state_v2.MAX_BODY_BYTES - len(raw)))[0] == 200
        utf8 = '{"x":"' + "가" * 1_700_000 + '"}'
        assert len(utf8) < state_v2.MAX_BODY_BYTES < len(utf8.encode())
        assert call(base, raw=utf8.encode()) == (413, {"ok": False, "error": "PAYLOAD_TOO_LARGE"})
        assert call(base)[1]["state"] == before[1]["state"]
        assert call(base)[1]["serverRevision"] == 2


@pytest.mark.parametrize("version", [1, 2])
def test_saved_json_preserves_format_and_utf8(tmp_path, document, version):
    path = "/api/state" if version == 1 else "/api/v2/state"
    payload = ({"childName": "합성 테스트"} if version == 1 else
               {"expectedServerRevision": 0, "state": document})
    with serving(tmp_path) as base:
        status, saved = call(base, path, payload)
        assert status == 200
        assert call(base, path) == (200, saved)
    encoded = (tmp_path / f"v{version}.json").read_bytes()
    # Text mode translates line endings on Windows, as both original writers did.
    assert encoded.decode("utf-8").replace("\r\n", "\n") == json.dumps(
        saved, ensure_ascii=False, indent=2 if version == 1 else None)
    expected_text = "합성 테스트" if version == 1 else "친구야"
    assert expected_text.encode("utf-8") in encoded
    assert not list(tmp_path.glob(f"v{version}.json.*.tmp"))


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("stage", ["replace", "fsync", "dump"])
def test_write_failure_preserves_memory_disk_and_restart(tmp_path, document, monkeypatch, version, stage):
    path = "/api/state" if version == 1 else "/api/v2/state"
    payload = ({"childName": "합성 테스트"} if version == 1 else
               {"expectedServerRevision": 0, "state": document})
    changed = ({"childName": "변경 테스트"} if version == 1 else
               {"expectedServerRevision": 1, "state": {**document, "revision": 8}})
    state_file = tmp_path / f"v{version}.json"
    unrelated_temp = state_file.with_suffix(".json.tmp")
    unrelated_temp.write_bytes(b"another writer's temporary file")
    with serving(tmp_path) as base:
        saved = call(base, path, payload)
        assert saved[0] == 200
        original = state_file.read_bytes()
        health = call(base, "/api/health")
        with monkeypatch.context() as patch:
            def fail_replace(*args, **kwargs):
                raise OSError("synthetic private path must not escape")
            target = json_store.json if stage == "dump" else json_store.os
            patch.setattr(target, stage, fail_replace)
            error = "Unable to persist dashboard state" if version == 1 else "STATE_WRITE_FAILED"
            assert call(base, path, changed) == (500, {"ok": False, "error": error})
            assert call(base, path) == saved
            assert call(base, "/api/health") == health
        assert state_file.read_bytes() == original
        assert not list(tmp_path.glob(f"v{version}.json.*.tmp"))
        assert unrelated_temp.read_bytes() == b"another writer's temporary file"
    with serving(tmp_path) as base:
        assert call(base, path) == saved


@pytest.mark.parametrize("broken", [
    b"{", b"\xff", b"{}", b'{"serverRevision":0,"state":{}}',
    b'{"serverRevision":true,"state":null}', b'{"serverRevision":1,"state":null}',
    b'{"serverRevision":0,"state":null,"extra":"synthetic"}',
])
def test_corrupt_store_is_never_replaced(tmp_path, document, broken):
    (tmp_path / "v2.json").write_bytes(broken)
    with serving(tmp_path) as base:
        expected = (500, {"ok": False, "error": "STATE_READ_FAILED"})
        assert call(base) == expected
        assert call(base, payload={"expectedServerRevision": 0, "state": document}) == expected
    assert (tmp_path / "v2.json").read_bytes() == broken


def test_revision_exhaustion_preserves_file(tmp_path, document):
    data = {"serverRevision": state_v2.MAX_REVISION, "state": document}
    (tmp_path / "v2.json").write_text(json.dumps(data), encoding="utf-8")
    with serving(tmp_path) as base:
        assert call(base, payload={"expectedServerRevision": state_v2.MAX_REVISION, "state": document}) == (
            409, {"ok": False, "error": "REVISION_CONFLICT"})
        assert call(base) == (200, data)


def test_cli_defaults_to_loopback_with_explicit_lan_option():
    parser = build_parser()
    assert parser.parse_args([]).host == "127.0.0.1"
    assert parser.parse_args(["--host", "0.0.0.0"]).host == "0.0.0.0"


@pytest.mark.parametrize("version", [1, 2])
def test_local_state_requires_json_content_type(tmp_path, document, version):
    path = "/api/state" if version == 1 else "/api/v2/state"
    payload = {"theme": "pororo"} if version == 1 else {"expectedServerRevision": 0, "state": document}
    with serving(tmp_path) as base:
        before = call(base, path)
        for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            request = Request(base + path, data=json.dumps(payload).encode(), headers={"Content-Type": kind})
            with pytest.raises(HTTPError) as error:
                OPENER.open(request, timeout=5)
            with error.value as rejected:
                assert rejected.status == 400
                assert json.loads(rejected.read()) == {"ok": False, "error": "INVALID_STATE"}
            assert call(base, path) == before
            assert not (tmp_path / f"v{version}.json").exists()
        assert call(base, path, payload)[0] == 200


def test_invalid_content_length(tmp_path):
    with serving(tmp_path) as base:
        port = int(base.rsplit(":", 1)[1])
        for length in ("-1", "junk"):
            connection = HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                connection.request("POST", "/api/v2/state", body=b"", headers={"Content-Length": length, "Content-Type": "application/json"})
                response = connection.getresponse()
                assert response.status == 400
                assert json.loads(response.read()) == {"ok": False, "error": "INVALID_STATE"}
            finally:
                connection.close()


@pytest.mark.parametrize("broken", [b"{", b"\xff", b"{}", b"[]",
                                     b'{"theme":"pororo"}', b"[" * 1100])
def test_corrupt_v1_is_protected_until_repaired_and_restarted(tmp_path, broken):
    path = tmp_path / "v1.json"
    path.write_bytes(broken)
    with serving(tmp_path) as base:
        expected = (500, {"ok": False, "error": "STATE_READ_FAILED"})
        assert call(base, "/api/state") == expected
        assert call(base, "/api/state", {"childName": "합성 변경"}) == expected
        assert call(base, "/api/health")[1]["legacyStateAvailable"] is False
        assert call(base)[0] == 200
    assert path.read_bytes() == broken
    repaired = default_dashboard_state("2028-02-29")
    path.write_text(json.dumps(repaired), encoding="utf-8")
    with serving(tmp_path) as base:
        assert call(base, "/api/state") == (200, repaired)


@pytest.mark.parametrize("raw", [b'{"theme":"synthetic-private-input"}',
                                 b'{"departureTime":"synthetic-private-input"}',
                                 b'[{"synthetic-private-input":true}]', b"[" * 1100])
def test_v1_errors_never_echo_input_or_log(tmp_path, capsys, raw):
    with serving(tmp_path) as base:
        before = call(base, "/api/state")
        assert call(base, "/api/state", raw=raw) == (400, {"ok": False, "error": "INVALID_STATE"})
        assert call(base, "/api/state") == before
    captured = capsys.readouterr()
    assert captured.err == captured.out == ""


@pytest.mark.parametrize("version", [1, 2])
def test_invalid_unicode_never_commits_even_without_file(tmp_path, document, version):
    server = start_server(ROOT / "web")
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.025}, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        path = "/api/state" if version == 1 else "/api/v2/state"
        before = call(base, path)
        document["preferences"]["childName"] = "\ud800"
        payload = ({"childName": "\ud800"} if version == 1 else
                   {"expectedServerRevision": 0, "state": document})
        assert call(base, path, raw=json.dumps(payload).encode()) == (
            400, {"ok": False, "error": "INVALID_STATE"})
        assert call(base, path) == before
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("headers", [
    [("Content-Length", "2"), ("Content-Length", "2")],
    [("Content-Length", "2"), ("Transfer-Encoding", "chunked")],
    [("Content-Length", "+2")],
])
def test_ambiguous_body_headers_are_rejected(tmp_path, version, headers):
    with serving(tmp_path) as base:
        port = int(base.rsplit(":", 1)[1])
        connection = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.putrequest("POST", "/api/state" if version == 1 else "/api/v2/state")
            connection.putheader("Content-Type", "application/json")
            for key, value in headers:
                connection.putheader(key, value)
            connection.endheaders(b"{}")
            response = connection.getresponse()
            assert response.status == 400
            assert response.getheader("Cache-Control") == "no-store"
            assert response.getheader("Content-Type") == "application/json; charset=utf-8"
            assert json.loads(response.read()) == {"ok": False, "error": "INVALID_STATE"}
        finally:
            connection.close()


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("kind", ["duplicate", "nonfinite", "nested_duplicate"])
def test_ambiguous_json_never_changes_a_saved_copy(tmp_path, document, version, kind):
    path = "/api/state" if version == 1 else "/api/v2/state"
    payload = ({"childName": "합성 보존"} if version == 1 else
               {"expectedServerRevision": 0, "state": document})
    if kind == "duplicate":
        raw = (b'{"childName":"first","childName":"second"}' if version == 1 else
               b'{"expectedServerRevision":99,"expectedServerRevision":1,"state":' +
               json.dumps(document).encode() + b'}')
    elif kind == "nonfinite":
        invalid = copy.deepcopy(document)
        invalid["preferences"]["location"]["lat"] = float("nan")
        raw = (b'{"location":{"id":"x","name":"x","lat":NaN,"lon":0}}' if version == 1 else
               json.dumps({"expectedServerRevision": 1, "state": invalid}).encode())
    else:
        raw = (b'{"customImages":{"stamp":null,"stamp":null}}' if version == 1 else
               json.dumps({"expectedServerRevision": 1, "state": document}).encode().replace(
                   b'"stamp": null', b'"stamp": null,"stamp": null'))
    with serving(tmp_path) as base:
        before = call(base, path, payload)
        encoded = (tmp_path / f"v{version}.json").read_bytes()
        assert call(base, path, raw=raw) == (400, {"ok": False, "error": "INVALID_STATE"})
        assert call(base, path) == before
        assert (tmp_path / f"v{version}.json").read_bytes() == encoded


@pytest.mark.parametrize("version", [1, 2])
def test_truncated_request_and_success_headers(tmp_path, version, capsys):
    path = "/api/state" if version == 1 else "/api/v2/state"
    with serving(tmp_path) as base:
        before = call(base, path)
        port = int(base.rsplit(":", 1)[1])
        connection = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request("POST", path, body=b"{}", headers={"Content-Length": "30", "Content-Type": "application/json"})
            connection.sock.shutdown(1)
            response = connection.getresponse()
            assert response.status == 400
            body = response.read()
            assert response.getheader("Content-Length") == str(len(body))
            assert response.getheader("X-Content-Type-Options") == "nosniff"
            assert json.loads(body) == {"ok": False, "error": "INVALID_STATE"}
        finally:
            connection.close()
        assert call(base, path) == before
        with OPENER.open(base + path, timeout=5) as response:
            body = response.read()
            assert response.getheader("Content-Length") == str(len(body))
            assert response.getheader("Cache-Control") == "no-store"
    assert capsys.readouterr().err == ""


def node(script):
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js unavailable")
    result = subprocess.run([node_bin, "--input-type=module", "-"], cwd=ROOT, input=script,
                            capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr + result.stdout
    return result.stdout


def test_python_javascript_image_and_state_validation_agree(document):
    cases = [document]
    for suffix in ("", "\n", "\r", "\r\n", "\nAA=="):
        for theme in (None, *THEMES):
            for step in AFTER:
                value = copy.deepcopy(document)
                if theme is None:
                    value["afterSchoolImages"][step] = IMAGE + suffix
                else:
                    value["afterSchoolImagesByTheme"] = {theme: {step: IMAGE + suffix}}
                cases.append(value)
    for path, value in [(("revision",), 2**53), (("days",), {"2026-02-29": {}}),
                        (("preferences", "departureTime"), "08:50\n"),
                        (("afterSchoolImagesByTheme",), {"unknown": {}})]:
        state = copy.deepcopy(document)
        target = state
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        cases.append(state)
    expected = [state_v2.STATE_VALIDATOR.is_valid(case) for case in cases]
    script = """
import {validateStateV2} from './web/routine_state.js?release=v43';
const cases = CASES;
console.log(JSON.stringify(cases.map(value => {
  try {validateStateV2(value); return true;} catch {return false;}
})));
""".replace("CASES", json.dumps(cases, ensure_ascii=True))
    assert json.loads(node(script)) == expected


def test_mirror_boot_restore_queue_failure_and_pause_contract(document):
    script = r"""
import assert from 'node:assert/strict';
import {createLocalStateSync} from './web/local_state_sync.js?release=v43';
import {validateStateV2} from './web/routine_state.js?release=v43';
const original = DOCUMENT;
const copy = value => structuredClone(value);
const response = (value, status=200) => ({ok: status === 200, status, json: async()=>copy(value)});
const deferred = () => {let resolve; const promise = new Promise(r => resolve=r); return {promise,resolve};};
function fixture({remote={serverRevision:0,state:null}, metadata=null, host='127.0.0.1',
  capability=true, legacy=false}={}) {
  const f = {remote:copy(remote), metadata:copy(metadata), local:{...copy(original),revision:0},
    calls:[], posts:[], restoreCalls:0, writeError:false};
  f.storage = {
    readDocument: async()=>copy(f.local),
    readMirrorMetadata: async()=>copy(f.metadata),
    writeMirrorMetadata: async value=>{if(f.writeError) throw Error('synthetic');
      f.metadata=copy(typeof value==='function'?value(copy(f.metadata)):value);},
    restoreInitial: async ({state,initializationToken,expectedRevision})=>{
      f.restoreCalls++;
      const restored = initializationToken === 'owner' && expectedRevision===0 && f.local.revision===0;
      if(restored) f.local={...copy(state),revision:1};
      return {restored,document:copy(f.local)};
    },
  };
  f.fetch = async(path,options={})=>{
    f.calls.push(path);
    if(f.offline) throw Error('synthetic offline');
    if(path.endsWith('health')) return response({ok:true,app:'family_dashboard',
      stateApiVersions:capability?[1,2]:[1],legacyStateAvailable:legacy});
    if(path==='./api/state') return response({legacy:true});
    if(options.method==='POST') {
      const body=JSON.parse(options.body); f.posts.push(body);
      if(f.postGate) {const gate=f.postGate; f.postGate=null; await gate.promise;}
      if(f.postFailure) return response({},f.postFailure);
      if(f.postMalformed) return response(f.postMalformed);
      if(body.expectedServerRevision!==f.remote.serverRevision) return response({},409);
      f.remote={serverRevision:f.remote.serverRevision+1,state:copy(body.state)};
      return response(f.remote);
    }
    if(f.getGate) {const gate=f.getGate; f.getGate=null; await gate.promise;}
    return response(f.remote);
  };
  f.make = () => createLocalStateSync({storage:f.storage,validateDocument:validateStateV2,
    location:{hostname:host,protocol:'http:'},fetchImpl:f.fetch,
    migrateLegacyState:()=>copy(original)});
  f.sync=f.make(); return f;
}
for (const host of ['yangduhi.github.io','family.example.invalid','10.example.invalid',
                    '192.168.1.2.example.invalid','172.16.2.300','172.32.1.2']) {
  const f=fixture({host}); await f.sync.bootstrapLocalMirror(); await f.sync.mirrorLatest(f.local);
  assert.equal(f.calls.length,0);
}
for (const host of ['localhost','10.1.2.3','192.168.0.9','172.16.0.1','172.31.255.254']) {
  const f=fixture({host}); await f.sync.bootstrapLocalMirror();
  assert.deepEqual(f.calls,['./api/health','./api/v2/state']);
}
{
  const f=fixture({capability:false}); await f.sync.bootstrapLocalMirror();
  await f.sync.mirrorLatest(f.local);
  assert.deepEqual(f.calls,['./api/health']);
}
{
  const f=fixture({remote:{serverRevision:5,state:original}});
  const result=await f.sync.bootstrapLocalMirror({eligibleForRestore:true,initializationToken:'owner'});
  assert.equal(result.restored,true); assert.equal(f.local.revision,1);
  assert.equal(result.document.revision,1); assert.equal(f.sync.getStatus().serverRevision,5);
}
for (const options of [{}, {eligibleForRestore:true,initializationToken:'other-tab'}]) {
  const f=fixture({remote:{serverRevision:5,state:original}});
  const result=await f.sync.bootstrapLocalMirror(options);
  assert.equal(result.restored,false); assert.equal(f.local.revision,0);
  assert.equal(result.paused,true); assert.equal(f.posts.length,0);
}
{
  const f=fixture({remote:{serverRevision:3,state:original}});
  const gate=deferred(); f.getGate=gate;
  const boot=f.sync.bootstrapLocalMirror({eligibleForRestore:true,initializationToken:'owner'});
  await new Promise(resolve=>setImmediate(resolve));
  f.local.revision=1; gate.resolve(); await boot;
  assert.equal(f.local.revision,1); assert.equal(f.sync.getStatus().paused,true);
}
for (const legacy of [false,true]) {
  const f=fixture({legacy});
  const result=await f.sync.bootstrapLocalMirror({eligibleForRestore:true,initializationToken:'owner'});
  assert.equal(result.restored,legacy);
  assert.equal(f.calls.includes('./api/state'),legacy);
}
{
  const f=fixture(); await f.sync.bootstrapLocalMirror();
  const gate=deferred(); f.postGate=gate;
  const first=f.sync.mirrorLatest({...original,revision:1});
  await new Promise(resolve=>setImmediate(resolve));
  f.sync.mirrorLatest({...original,revision:2});
  f.sync.mirrorLatest({...original,revision:3});
  f.sync.mirrorLatest({...original,revision:2}); // An older callback cannot replace the queued latest.
  gate.resolve(); await first;
  assert.deepEqual(f.posts.map(body=>body.state.revision),[1,3]);
  assert.deepEqual(f.posts.map(body=>body.expectedServerRevision),[0,1]);
  assert.equal(f.local.revision,0); // Responses never mutate the local document.
}
for (const failure of [400,409,413,500]) {
  const f=fixture(); await f.sync.bootstrapLocalMirror();
  f.local={...original,revision:8}; f.postFailure=failure;
  await f.sync.mirrorLatest(f.local);
  assert.equal(f.metadata.paused,true);
  f.sync=f.make(); await f.sync.bootstrapLocalMirror();
  await f.sync.mirrorLatest({...original,revision:9});
  assert.equal(f.posts.length,1); assert.equal(f.local.revision,8);
  f.postFailure=null; f.remote={serverRevision:4,state:original};
  await f.sync.syncNow();
  assert.equal(f.posts.length,2); assert.equal(f.posts[1].expectedServerRevision,4);
  assert.equal(f.posts[1].state.revision,8);
  assert.equal(f.metadata.paused,false);
}
for (const metadata of [null,{paused:false,serverRevision:1,reason:null},{}]) {
  const f=fixture({metadata,remote:{serverRevision:3,state:original}});
  await f.sync.bootstrapLocalMirror(); await f.sync.mirrorLatest(f.local);
  assert.equal(f.posts.length,0); assert.equal(f.sync.getStatus().paused,true);
}
for (const remote of [{},[],{serverRevision:true,state:null},{serverRevision:1,state:null},
  {serverRevision:0,state:original},{serverRevision:1,state:{}},
  {serverRevision:0,state:null,extra:true}]) {
  const f=fixture({remote});
  await f.sync.bootstrapLocalMirror({eligibleForRestore:true,initializationToken:'owner'});
  await f.sync.mirrorLatest(f.local);
  assert.equal(f.posts.length,0); assert.equal(f.restoreCalls,0);
  assert.equal(f.sync.getStatus().paused,true);
}
{
  const f=fixture(); await f.sync.bootstrapLocalMirror(); f.writeError=true;
  await f.sync.mirrorLatest(f.local); assert.equal(f.posts.length,0);
  assert.equal(f.sync.getStatus().paused,true);
}
{
  const f=fixture(); f.offline=true;
  await f.sync.bootstrapLocalMirror();
  assert.equal(f.sync.getStatus().available,false);
  f.offline=false; await f.sync.syncNow();
  assert.equal(f.posts.length,1); assert.equal(f.sync.getStatus().paused,false);
}
for (const postMalformed of [{serverRevision:2,state:original},{serverRevision:1,state:{}},
  {serverRevision:1,state:{...original,revision:999}},{}]) {
  const f=fixture(); await f.sync.bootstrapLocalMirror(); f.postMalformed=postMalformed;
  await f.sync.mirrorLatest(f.local); assert.equal(f.sync.getStatus().paused,true);
  f.sync=f.make(); await f.sync.bootstrapLocalMirror(); await f.sync.mirrorLatest(f.local);
  assert.equal(f.posts.length,1);
}
{
  const f=fixture(); await f.sync.bootstrapLocalMirror(); f.postFailure=409;
  await f.sync.mirrorLatest(f.local); await f.sync.syncNow();
  assert.equal(f.posts.length,2); assert.equal(f.metadata.paused,true);
}
{
  const f=fixture(); await f.sync.bootstrapLocalMirror();
  const gate=deferred(); f.postGate=gate;
  const pending=f.sync.mirrorLatest(f.local);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(f.metadata.reason,'SYNC_IN_FLIGHT');
  const restart=f.make(); await restart.bootstrapLocalMirror();
  await restart.mirrorLatest(f.local); assert.equal(f.posts.length,1);
  gate.resolve(); await pending;
}
console.log('mirror contract passed');
""".replace("DOCUMENT", json.dumps(document, ensure_ascii=True))
    assert "mirror contract passed" in node(script)


def test_browser_conflict_survives_reload_and_explicit_sync(tmp_path, document):
    from playwright.sync_api import sync_playwright

    with serving(tmp_path) as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("**/t06-preview", lambda route: route.fulfill(
            content_type="text/html", body="<!doctype html><title>T06 synthetic mirror</title>"))
        posts = []
        page.on("request", lambda request: posts.append(request.url)
                if request.method == "POST" and "/api/v2/state" in request.url else None)
        setup = """async (document) => {
          const {createLocalStateSync}=await import('/local_state_sync.js?release=v43');
          const {validateStateV2}=await import('/routine_state.js?release=v43');
          if(!localStorage.getItem('t06-document')) localStorage.setItem('t06-document',JSON.stringify(document));
          window.mirror=createLocalStateSync({validateDocument:validateStateV2,storage:{
            readDocument:async()=>JSON.parse(localStorage.getItem('t06-document')),
            readMirrorMetadata:async()=>JSON.parse(localStorage.getItem('t06-mirror')),
            writeMirrorMetadata:async meta=>localStorage.setItem('t06-mirror',JSON.stringify(
              typeof meta==='function'?meta(JSON.parse(localStorage.getItem('t06-mirror'))):meta)),
            restoreInitial:async()=>({restored:false,document:null})
          }});
          return mirror.bootstrapLocalMirror();
        }"""
        try:
            page.goto(base + "/t06-preview")
            assert page.evaluate(setup, document)["available"] is True
            assert call(base, payload={"expectedServerRevision": 0, "state": document})[0] == 200
            assert page.evaluate("async()=>mirror.mirrorLatest(await JSON.parse(localStorage.getItem('t06-document')))")[
                "error"] == "REVISION_CONFLICT"
            assert len(posts) == 1
            page.reload()
            assert page.evaluate(setup, document)["paused"] is True
            page.evaluate("async()=>mirror.mirrorLatest(JSON.parse(localStorage.getItem('t06-document')))")
            assert len(posts) == 1
            assert page.evaluate("async()=>mirror.syncNow()")["paused"] is False
            assert len(posts) == 2
            assert call(base) == (200, {"serverRevision": 2, "state": document})
        finally:
            browser.close()


def test_mirror_resume_is_serialized_and_timeout_preserves_uncertainty(document):
    script = r"""
import assert from 'node:assert/strict';
import {createLocalStateSync} from './web/local_state_sync.js?release=v43';
import {validateStateV2} from './web/routine_state.js?release=v43';
const original = DOCUMENT;
const turn = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => {let resolve; const promise=new Promise(r=>resolve=r); return {promise,resolve};};
const response = value => ({ok:true,status:200,json:async()=>structuredClone(value)});
function fixture() {
  const f={local:structuredClone(original),meta:null,remote:{serverRevision:0,state:null},posts:[]};
  f.make=()=>createLocalStateSync({validateDocument:validateStateV2,requestTimeoutMs:100,
    location:{hostname:'127.0.0.1',protocol:'http:'},storage:{
      readDocument:async()=>structuredClone(f.local),
      readMirrorMetadata:async()=>structuredClone(f.meta),
      writeMirrorMetadata:async value=>{f.meta=structuredClone(
        typeof value==='function'?value(structuredClone(f.meta)):value);return structuredClone(f.meta);},
    },fetchImpl:async(path,options={})=>{
      if(path.endsWith('health')) return response({ok:true,app:'family_dashboard',stateApiVersions:[2]});
      if(options.method==='POST') {
        const body=JSON.parse(options.body);f.posts.push(body);
        if(f.postGate) await f.postGate.promise;
        f.remote={serverRevision:f.remote.serverRevision+1,state:body.state};
        return response(f.remote);
      }
      const snapshot=structuredClone(f.remote);
      if(f.getGate) {const gate=f.getGate;f.getGate=null;await gate.promise;}
      return response(snapshot);
    }});
  f.sync=f.make();return f;
}
{
  const f=fixture();await f.sync.bootstrapLocalMirror();
  const gate=deferred();f.getGate=gate;
  const resume1=f.sync.syncNow();const resume2=f.sync.syncNow();await turn();
  f.local={...original,revision:9};
  const automatic=f.sync.mirrorLatest(f.local);await turn();
  assert.equal(f.posts.length,0,'automatic POST must wait for explicit recheck');
  gate.resolve();await Promise.all([resume1,resume2,automatic]);
  assert.equal(f.posts.length,1,'repeated resume shares one operation');
  assert.equal(f.posts[0].state.revision,9);assert.equal(f.meta.paused,false);
}
{
  const f=fixture();await f.sync.bootstrapLocalMirror();
  const gate=deferred();f.postGate=gate;
  const pending=f.sync.mirrorLatest(f.local);
  const result=await Promise.race([pending,new Promise(resolve=>setTimeout(()=>resolve(null),1000))]);
  assert.ok(result,'hung transport must settle');assert.equal(result.paused,true);
  assert.equal(f.meta.paused,true);assert.equal(f.posts.length,1);
  gate.resolve();await turn();assert.equal(f.sync.getStatus().paused,true);
  assert.equal(f.meta.paused,true,'late successful response must not clear uncertainty');
  f.postGate=null;await f.sync.syncNow();
  assert.equal(f.posts.length,2);assert.equal(f.posts[1].expectedServerRevision,1);
  assert.equal(f.meta.paused,false);assert.equal(f.local.revision,original.revision);
}
{
  const f=fixture();await f.sync.bootstrapLocalMirror();
  await f.sync.mirrorLatest({...original,revision:9});
  await f.sync.mirrorLatest({...original,revision:9});
  await f.sync.mirrorLatest({...original,revision:8});
  assert.equal(f.posts.length,1,'duplicate or reversed callbacks must not rewrite mirror');
}
{
  const f=fixture();await f.sync.bootstrapLocalMirror();
  const other=f.make();await other.bootstrapLocalMirror();
  const gate=deferred();f.postGate=gate;
  const one=f.sync.mirrorLatest(f.local);const two=other.mirrorLatest(f.local);
  await turn();assert.equal(f.posts.length,1,'two tabs cannot claim the same baseline');
  gate.resolve();await Promise.all([one,two]);
  assert.equal(f.meta.paused,true,'late success cannot clear the other tab pause');
}
console.log('serialized recovery passed');
""".replace("DOCUMENT", json.dumps(document, ensure_ascii=True))
    assert "serialized recovery passed" in node(script)


def test_two_mirrors_claim_real_indexeddb_baseline_atomically(tmp_path, document):
    from playwright.sync_api import sync_playwright

    with serving(tmp_path) as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("**/t06-preview", lambda route: route.fulfill(
            content_type="text/html", body="<!doctype html><title>Synthetic mirror ownership</title>"))
        try:
            page.goto(base + "/t06-preview")
            result = page.evaluate("""async () => {
              const {createLocalStateSync}=await import('/local_state_sync.js?release=v43');
              const {validateStateV2}=await import('/routine_state.js?release=v43');
              const store=await import('/routine_store.js?release=v43');
              const boot=await store.bootstrapDashboard(new Date('2028-02-29T08:00:00+09:00'));
              let release,posts=0;
              const gate=new Promise(resolve=>release=resolve);
              const make=()=>createLocalStateSync({validateDocument:validateStateV2,storage:{
                readDocument:store.readState,readMirrorMetadata:store.readMirrorMeta,
                writeMirrorMetadata:store.writeMirrorMeta,
              },fetchImpl:async(path,options)=>{
                if(options.method==='POST') {posts++;await gate;}
                return fetch(path,options);
              }});
              const one=make(),two=make();
              await one.bootstrapLocalMirror();await two.bootstrapLocalMirror();
              const first=one.mirrorLatest(boot.document),second=two.mirrorLatest(boot.document);
              const loser=await Promise.race([first,second]);
              const beforeRelease=posts;
              release();await Promise.all([first,second]);
              return {posts,beforeRelease,loser,meta:await store.readMirrorMeta(),
                local:await store.readState()};
            }""")
            assert result["beforeRelease"] == result["posts"] == 1
            assert result["loser"]["error"] == "REVISION_CONFLICT"
            assert result["meta"]["paused"] is True
            assert result["local"]["revision"] == 0
            assert call(base) == (200, {"serverRevision": 1, "state": result["local"]})
        finally:
            browser.close()


@pytest.mark.parametrize("race", [False, True])
def test_real_store_restore_ownership_and_concurrent_commit(tmp_path, document, race):
    from playwright.sync_api import sync_playwright

    document["preferences"]["childName"] = "서버 합성"
    with serving(tmp_path) as base, sync_playwright() as playwright:
        assert call(base, payload={"expectedServerRevision": 0, "state": document})[0] == 200
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("**/t06-preview", lambda route: route.fulfill(
            content_type="text/html", body="<!doctype html><title>T06 synthetic storage</title>"))
        try:
            page.goto(base + "/t06-preview")
            result = page.evaluate("""async (race) => {
              const {createLocalStateSync}=await import('/local_state_sync.js?release=v43');
              const {validateStateV2}=await import('/routine_state.js?release=v43');
              const store=await import('/routine_store.js?release=v43');
              const boot=await store.bootstrapDashboard(new Date('2028-02-29T08:00:00+09:00'));
              let release,received;
              const gate=new Promise(resolve=>release=resolve);
              const responseReady=new Promise(resolve=>received=resolve);
              const mirror=createLocalStateSync({validateDocument:validateStateV2,storage:{
                readDocument:store.readState,
                readMirrorMetadata:store.readMirrorMeta,
                writeMirrorMetadata:store.writeMirrorMeta,
                restoreInitial:({state,initializationToken})=>store.restoreInitialState(initializationToken,state)
              },fetchImpl:async(path,options)=>{
                const response=await fetch(path,options);
                if(path==='./api/v2/state' && options.method!=='POST' && race) {
                  received(); await gate;
                }
                return response;
              }});
              const pending=mirror.bootstrapLocalMirror({eligibleForRestore:!!boot.bootstrapToken,
                initializationToken:boot.bootstrapToken});
              if(race) {
                await responseReady;
                await store.commitCommand({type:'complete',context:boot.context,
                  expectedRevision:boot.revision,payload:{stepId:'step1'}});
                release();
              }
              const restored=await pending;
              const current=await store.readState();
              const otherBoot=await store.bootstrapDashboard(new Date('2028-02-29T08:00:00+09:00'));
              return {restored:restored.restored,current,otherToken:otherBoot.bootstrapToken};
            }""", race)
            assert result["restored"] is (not race)
            assert result["current"]["revision"] == 1
            assert result["otherToken"] is None
            current = result["current"]
            if race:
                assert current["days"]["2028-02-29"]["morning"]["steps"]["step1"] == "done"
                assert current["preferences"]["childName"] != "서버 합성"
            else:
                assert current["preferences"]["childName"] == "서버 합성"
        finally:
            browser.close()
