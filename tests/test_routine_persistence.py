"""Real Chromium/IndexedDB transactions on a synthetic, app-independent loopback origin."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from jsonschema import Draft202012Validator
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-02T03:00:00Z"
TODAY = "2026-12-02"
HARNESS = """async () => {
  window.store = await import('/web/routine_store.js?release=v28');
  window.state = await import('/web/routine_state.js?release=v28');
  window.routines = await import('/web/routines.js?release=v28');
  window.now = new Date('2026-12-02T03:00:00Z');
  window.ctx = {dateKey:'2026-12-02',routineId:'after_school'};
  window.boot = () => store.bootstrapDashboard(now);
  window.cmd = (revision,type,payload={},context=ctx) => store.commitCommand({context,expectedRevision:revision,type,payload});
  window.patch = (preferencesPatch={},feedbackPatch={},afterSchoolImagesPatch={}) =>
    ({preferencesPatch,feedbackPatch,afterSchoolImagesPatch});
  window.raw = (key, value, write=false) => new Promise((resolve,reject) => {
    const opening=indexedDB.open('family_dashboard_state_v2',1);
    opening.onupgradeneeded=()=>opening.result.createObjectStore('documents');
    opening.onsuccess=()=> {
      const db=opening.result;
      const tx=db.transaction('documents',write?'readwrite':'readonly');
      const request=write ? tx.objectStore('documents').put(value,key) : tx.objectStore('documents').get(key);
      tx.oncomplete=()=>{db.close();resolve(request.result ?? null);};
      tx.onabort=()=>{db.close();reject(tx.error);};
    };
    opening.onerror=()=>reject(opening.error);
  });
  window.fault = (kind) => {
    const original=IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put=function(value,key) {
      if (key==='state' && kind==='throw') throw new DOMException('synthetic quota','QuotaExceededError');
      const request=original.call(this,value,key);
      if(key==='state' && kind==='abort') request.onsuccess=()=>this.transaction.abort();
      return request;
    };
    return () => {IDBObjectStore.prototype.put=original;};
  };
  window.errorOf = async (operation) => {
    try { await operation(); return {unexpectedSuccess:true}; }
    catch(error) { return {code:error.code,
      ...(error.document ? {revision:error.document.revision} : {}),
      ...(Object.hasOwn(error,'effects') ? {effects:error.effects} : {})}; }
  };
}"""


@pytest.fixture(scope="module")
def routine_browser():
    allowed = {"assets.js", "routines.js", "routine_state.js", "routine_store.js"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/":
                body = b"<!doctype html><title>Synthetic state test</title>"
                content_type = "text/html"
            elif path.startswith("/web/") and path.removeprefix("/web/") in allowed:
                body = (ROOT / path.removeprefix("/")).read_bytes()
                content_type = "text/javascript"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            yield browser, f"http://127.0.0.1:{server.server_port}/"
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def tab(routine_browser):
    browser, origin = routine_browser
    context = browser.new_context(timezone_id="UTC", service_workers="block")
    page = context.new_page()
    page.goto(origin)
    page.evaluate(HARNESS)
    try:
        yield page
    finally:
        context.close()


def second_tab(tab):
    page = tab.context.new_page()
    page.goto(tab.url)
    page.evaluate(HARNESS)
    return page


def race_tabs(tab, other, expression):
    """Release two real tabs in response to one channel signal, then inspect both outcomes."""
    for page in [tab, other]:
        page.evaluate("""expression => {
          window.pendingRace=new Promise(resolve=> {
            const channel=new BroadcastChannel('synthetic-routine-race');
            channel.onmessage=()=> {
              channel.close();
              Promise.resolve().then(()=>eval(expression)).then(
                value=>resolve({value}), error=>resolve({code:error.code,document:error.document}));
            };
          });
        }""", expression)
    tab.evaluate("""() => {
      const channel=new BroadcastChannel('synthetic-routine-race');
      channel.postMessage('start'); channel.close();
    }""")
    return [page.evaluate("pendingRace") for page in [tab, other]]


def test_bootstrap_kst_restart_and_open_context(tab):
    result = tab.evaluate("""async () => {
      const initial=await boot();
      const selected=await cmd(initial.revision,'selectRoutine');
      await cmd(selected.revision,'complete',{stepId:'shoes_away'});
      return {initial,selected};
    }""")
    assert result["initial"]["bootstrapToken"]
    assert result["initial"]["context"] == {"dateKey": TODAY, "routineId": "morning"}
    assert result["initial"]["revision"] == 0
    tab.reload()
    tab.evaluate(HARNESS)
    restarted = tab.evaluate("boot()")
    assert restarted["bootstrapToken"] is None
    assert restarted["context"] == {"dateKey": TODAY, "routineId": "after_school"}
    assert restarted["document"]["days"][TODAY]["after_school"]["doneOrder"] == ["shoes_away"]
    result = tab.evaluate("""async () => {
      const newBoot=await store.bootstrapDashboard(new Date('2026-12-02T15:00:00Z'));
      const oldCommit=await cmd(newBoot.revision,'complete',{stepId:'outerwear_away'});
      return {newBoot,oldCommit};
    }""")
    assert result["newBoot"]["context"] == {"dateKey": "2026-12-03", "routineId": "morning"}
    assert result["oldCommit"]["context"] == {"dateKey": TODAY, "routineId": "after_school"}
    assert result["oldCommit"]["document"]["days"]["2026-12-03"]["morning"]["doneOrder"] == []


def test_original_v1_and_feedback_are_preserved_and_never_reimported(tab):
    result = tab.evaluate("""async () => {
      const rawState=' {"theme":"tayo","childName":"테스트","lastStampedDate":"2026-11-30","stepsCompleted":[true,false,true,false],"customImages":{"step1":"data:image/png;base64,AAAA"}} ';
      const rawFeedback=' {"finalJingle":false,"reduceMotion":true} ';
      const celebrationDay='2026-11-29';
      localStorage.setItem('family_dashboard_state_v1',rawState);
      localStorage.setItem('family_dashboard_stamp_feedback_v1',rawFeedback);
      localStorage.setItem('family_dashboard_stamp_celebration_day',celebrationDay);
      const first=await boot();
      const backup=await raw('legacy-v1-backup');
      const again=await boot();
      const originals={rawState,rawFeedback,celebrationDay};
      return {first,again,backup,originals,local:localStorage.getItem('family_dashboard_state_v1')};
    }""")
    assert result["backup"] == result["originals"]
    assert result["local"] == result["originals"]["rawState"]
    assert result["first"]["bootstrapToken"] is None
    doc = result["first"]["document"]
    assert doc["days"]["2026-11-30"]["morning"]["doneOrder"] == ["step1", "step3"]
    assert doc["days"]["2026-11-29"]["morning"]["finaleClaimed"] is True
    assert doc["days"][TODAY]["morning"]["doneOrder"] == []
    assert doc["preferences"]["theme"] == doc["afterSchoolSettings"]["theme"] == "tayo"
    assert doc["feedback"] == {"finalJingle": False, "reduceMotion": True}
    assert result["again"]["document"] == doc
    assert tab.evaluate("""async () => {
      const getItem=Storage.prototype.getItem;
      Storage.prototype.getItem=()=>{throw new Error('v1 must not be read');};
      try { return (await boot()).document.revision; } finally {Storage.prototype.getItem=getItem;}
    }""") == 0


@pytest.mark.parametrize("kind", ["throw", "abort"])
def test_migration_failure_rolls_back_backup_state_and_owner_then_retries(tab, kind):
    result = tab.evaluate("""async kind => {
      localStorage.setItem('family_dashboard_state_v1','{"theme":"pororo","lastStampedDate":"2026-12-01","stepsCompleted":[true,false,false,false]}');
      const undoFault=fault(kind);
      const failed=await errorOf(boot);
      undoFault();
      const incomplete={state:await raw('state'),backup:await raw('legacy-v1-backup'),meta:await raw('bootstrap-meta')};
      const retry=await boot();
      return {failed,incomplete,retry,backup:await raw('legacy-v1-backup')};
    }""", kind)
    assert result["failed"]["code"] == "STORAGE_WRITE_FAILED"
    assert "effects" not in result["failed"]
    assert result["incomplete"] == {"state": None, "backup": None, "meta": None}
    assert result["retry"]["document"]["days"]["2026-12-01"]["morning"]["doneOrder"] == ["step1"]
    assert result["backup"]["rawState"].startswith('{"theme":"pororo"')


def test_concurrent_bootstraps_have_exactly_one_restore_owner(tab):
    other = second_tab(tab)
    results = race_tabs(tab, other, "boot()")
    first, second = [result["value"] for result in results]
    assert bool(first["bootstrapToken"]) != bool(second["bootstrapToken"])
    assert first["document"] == second["document"]
    assert tab.evaluate("raw('bootstrap-meta')")["token"] == (first["bootstrapToken"] or second["bootstrapToken"])


def test_simultaneous_tab_commands_commit_exactly_one_revision(tab):
    tab.evaluate("boot()")
    other = second_tab(tab)
    results = race_tabs(tab, other, "cmd(0,'complete',{stepId:'shoes_away'})")
    winners = [result["value"] for result in results if "value" in result]
    losers = [result for result in results if "code" in result]
    assert len(winners) == len(losers) == 1
    assert winners[0]["revision"] == 1
    assert losers[0]["code"] == "REVISION_CONFLICT"
    assert losers[0]["document"] == winners[0]["document"]
    assert tab.evaluate("store.readState()") == winners[0]["document"]


def test_concurrent_tabs_cas_and_effect_free_invalidation(tab):
    initial = tab.evaluate("boot()")
    other = second_tab(tab)
    other.evaluate("""() => {
      window.events=[];
      window.stop=store.subscribeToState(change=>events.push(change));
    }""")
    # Both commands are offered the same observed revision; the second must not replay.
    tab.evaluate("window.pending=cmd(0,'complete',{stepId:'shoes_away'})")
    rejected = other.evaluate("errorOf(()=>cmd(0,'complete',{stepId:'shoes_away'}))")
    winner = tab.evaluate("pending")
    assert initial["revision"] == 0
    assert winner["revision"] == 1
    assert winner["effects"]["stampStepId"] == "shoes_away"
    assert rejected == {"code": "REVISION_CONFLICT", "revision": 1}
    other.wait_for_function("events.length === 1")
    event = other.evaluate("events[0]")
    assert event["document"] == winner["document"]
    assert event["effects"] == {"stampStepId": None, "undoStepId": None, "completionStepIds": [], "playFinale": False}
    assert other.evaluate("ctx") == {"dateKey": TODAY, "routineId": "after_school"}
    assert other.evaluate("async () => (await store.readState()).revision") == 1
    other.evaluate("stop()")


def test_focus_refresh_without_broadcast_channel_and_no_replay(tab):
    tab.evaluate("boot()")
    other = second_tab(tab)
    other.evaluate("""() => {
      window.BroadcastChannel=undefined;
      window.events=[];
      window.stop=store.subscribeToState(change=>events.push(change));
    }""")
    saved = tab.evaluate("cmd(0,'complete',{stepId:'shoes_away'})")
    other.evaluate("dispatchEvent(new Event('focus'))")
    other.wait_for_function("events.length === 1")
    assert other.evaluate("events[0].revision") == saved["revision"]
    assert other.evaluate("events[0].effects.stampStepId") is None
    other.evaluate("dispatchEvent(new Event('focus'))")
    other.evaluate("store.readState()")
    assert other.evaluate("events.length") == 1
    other.evaluate("stop()")


def test_subscriber_render_failure_is_not_reported_as_a_storage_failure(tab):
    tab.evaluate("boot()")
    result = tab.evaluate("""async () => {
      window.events=[];
      const stop=store.subscribeToState(change=>{events.push(change); throw new Error('synthetic renderer failure');});
      const saved=await cmd(0,'complete',{stepId:'shoes_away'});
      return {saved};
    }""")
    tab.wait_for_function("events.length >= 1")
    assert tab.evaluate("events.length") == 1
    assert tab.evaluate("events[0].error") is None
    assert tab.evaluate("store.readState()") == result["saved"]["document"]


@pytest.mark.parametrize("kind", ["throw", "abort"])
def test_failed_complete_keeps_document_and_claim_then_can_retry(tab, kind):
    result = tab.evaluate("""async kind => {
      await boot();
      let result=await cmd(0,'setCoatSkipped',{skipped:true});
      result=await cmd(result.revision,'complete',{stepId:'shoes_away'});
      result=await cmd(result.revision,'complete',{stepId:'bag_away'});
      const before=result.document;
      const undoFault=fault(kind);
      const failed=await errorOf(()=>cmd(before.revision,'complete',{stepId:'wash_hands'}));
      undoFault();
      const after=await store.readState();
      const retry=await cmd(before.revision,'complete',{stepId:'wash_hands'});
      return {failed,before,after,retry};
    }""", kind)
    assert result["failed"]["code"] == "STORAGE_WRITE_FAILED"
    assert "effects" not in result["failed"]
    assert result["before"] == result["after"]
    assert result["after"]["days"][TODAY]["after_school"]["finaleClaimed"] is False
    assert result["retry"]["effects"]["playFinale"] is True
    tab.reload()
    tab.evaluate(HARNESS)
    assert tab.evaluate("async () => (await boot()).effects.playFinale") is False
    assert tab.evaluate("async () => (await store.readState()).days['2026-12-02'].after_school.finaleClaimed") is True


@pytest.mark.parametrize("routine_id", ["morning", "after_school"])
def test_first_settings_split_and_backup_are_atomic_and_once(tab, routine_id):
    result = tab.evaluate("""async routineId => {
      const old=state.migrateLegacyV1(null,null,null,'2026-12-02');
      old.preferences.theme='tayo'; old.preferences.soundEnabled=true;
      old.preferences.customImages.stamp='data:image/png;base64,OLD';
      delete old.afterSchoolSettings;
      await raw('state',old,true);
      const context={dateKey:'2026-12-02',routineId};
      const undoFault=fault('abort');
      const failed=await errorOf(()=>cmd(0,'updatePreferences',patch({theme:'pororo',soundEnabled:false}),context));
      undoFault();
      const afterFailure={document:await store.readState(),backup:await raw('pre-r5-state-backup')};
      const saved=await cmd(0,'updatePreferences',patch({theme:'pororo',soundEnabled:false}),context);
      await cmd(saved.revision,'updatePreferences',patch({customImages:{stamp:null}}),context);
      return {old,failed,afterFailure,saved,backup:await raw('pre-r5-state-backup'),final:await store.readState()};
    }""", routine_id)
    assert result["failed"]["code"] == "STORAGE_WRITE_FAILED"
    assert result["afterFailure"]["document"] == result["old"]
    assert result["afterFailure"]["backup"] is None
    assert result["backup"] == result["old"]
    doc = result["saved"]["document"]
    target = "preferences" if routine_id == "morning" else "afterSchoolSettings"
    other = "afterSchoolSettings" if routine_id == "morning" else "preferences"
    assert doc[target]["theme"] == "pororo"
    assert doc[target]["soundEnabled"] is False
    assert doc[other]["theme"] == "tayo"
    assert doc[other]["soundEnabled"] is True
    assert result["final"][target]["customImages"]["stamp"] is None
    assert result["final"][other]["customImages"]["stamp"] == "data:image/png;base64,OLD"


def test_competing_first_settings_edits_keep_original_snapshot(tab):
    tab.evaluate("""async () => {
      const old=(await boot()).document;
      delete old.afterSchoolSettings;
      old.preferences.theme='tayo';
      await raw('state',old,true);
    }""")
    other = second_tab(tab)
    winner = tab.evaluate("cmd(0,'updatePreferences',patch({theme:'pororo'}),{dateKey:'2026-12-02',routineId:'morning'})")
    rejected = other.evaluate("errorOf(()=>cmd(0,'updatePreferences',patch({theme:'numberblocks'})))")
    assert rejected["code"] == "REVISION_CONFLICT"
    assert winner["document"]["afterSchoolSettings"]["theme"] == "tayo"
    assert tab.evaluate("raw('pre-r5-state-backup')")["preferences"]["theme"] == "tayo"
    other.evaluate("cmd(1,'updatePreferences',patch({theme:'numberblocks'}))")
    final = tab.evaluate("store.readState()")
    assert final["preferences"]["theme"] == "pororo"
    assert final["afterSchoolSettings"]["theme"] == "numberblocks"
    assert tab.evaluate("raw('pre-r5-state-backup')")["revision"] == 0


def test_sixteen_slots_preserved_across_restart_and_late_conflict(tab):
    result = tab.evaluate("""async () => {
      let result=await boot();
      result=await cmd(result.revision,'updatePreferences',patch({}, {},{bag_away:'data:image/png;base64,COMMON'}));
      for (const themeId of routines.THEME_IDS) for(const stepId of routines.AFTER_SCHOOL_STEP_IDS) {
        result=await cmd(result.revision,'updatePreferences',{...patch(),afterSchoolThemeImagePatch:{themeId,stepId,value:`data:image/png;base64,${themeId}${stepId}`}});
      }
      const before=result.document;
      result=await cmd(result.revision,'updatePreferences',{...patch(),afterSchoolThemeImagePatch:{themeId:'tayo',stepId:'bag_away',value:null}});
      const late=await errorOf(()=>cmd(before.revision,'updatePreferences',{...patch(),afterSchoolThemeImagePatch:{themeId:'pororo',stepId:'bag_away',value:null}}));
      return {before,result,late};
    }""")
    expected = result["before"]
    expected["afterSchoolImagesByTheme"]["tayo"]["bag_away"] = None
    expected["revision"] += 1
    assert result["result"]["document"] == expected
    assert result["late"]["code"] == "REVISION_CONFLICT"
    tab.reload()
    tab.evaluate(HARNESS)
    assert tab.evaluate("async () => (await boot()).document") == expected
    schema = json.loads((ROOT / "contracts/api/dashboard_state_v2.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(expected)


def test_restore_ownership_local_revision_and_once_only(tab):
    result = tab.evaluate("""async () => {
      const booted=await boot();
      const remote=state.migrateLegacyV1({theme:'pororo'},null,null,'2026-12-01');
      remote.revision=999;
      const first=await store.restoreInitialState(booted.bootstrapToken,remote);
      const second=await store.restoreInitialState(booted.bootstrapToken,remote);
      return {booted,first,second};
    }""")
    assert result["first"]["restored"] is True
    assert result["first"]["revision"] == 1
    assert result["first"]["document"]["preferences"]["theme"] == "pororo"
    assert TODAY in result["first"]["document"]["days"]
    assert result["first"]["effects"]["stampStepId"] is None
    assert result["second"]["restored"] is False
    assert result["second"]["document"] == result["first"]["document"]


def test_restore_failure_keeps_owner_and_default_state_for_retry(tab):
    result = tab.evaluate("""async () => {
      const initial=await boot();
      const remote=state.migrateLegacyV1({theme:'pororo'},null,null,'2026-12-02');
      const undoFault=fault('abort');
      const failed=await errorOf(()=>store.restoreInitialState(initial.bootstrapToken,remote));
      undoFault();
      const after=await store.readState();
      const meta=await raw('bootstrap-meta');
      const retry=await store.restoreInitialState(initial.bootstrapToken,remote);
      return {initial,failed,after,meta,retry};
    }""")
    assert result["failed"]["code"] == "STORAGE_WRITE_FAILED"
    assert result["after"] == result["initial"]["document"]
    assert result["meta"]["restoreEligible"] is True
    assert result["meta"]["token"] == result["initial"]["bootstrapToken"]
    assert result["retry"]["restored"] is True
    assert result["retry"]["revision"] == 1


def test_invalid_remote_does_not_replace_default_or_consume_owner(tab):
    result = tab.evaluate("""async () => {
      const initial=await boot();
      const bad=structuredClone(initial.document);
      bad.afterSchoolImages.bag_away='blob:invalid';
      const failed=await errorOf(()=>store.restoreInitialState(initial.bootstrapToken,bad));
      return {initial,failed,after:await store.readState(),meta:await raw('bootstrap-meta')};
    }""")
    assert result["failed"]["code"] == "INVALID_STORED_STATE"
    assert result["after"] == result["initial"]["document"]
    assert result["meta"]["restoreEligible"] is True


def test_late_restore_after_local_command_or_other_boot_is_ignored(tab):
    first = tab.evaluate("boot()")
    other = second_tab(tab)
    assert other.evaluate("boot()")["bootstrapToken"] is None
    assert other.evaluate("store.restoreInitialState(null, state.migrateLegacyV1({theme:'pororo'},null,null,'2026-12-02'))")["restored"] is False
    current = tab.evaluate("cmd(0,'complete',{stepId:'shoes_away'})")
    late = tab.evaluate("""token => store.restoreInitialState(token,
      state.migrateLegacyV1({theme:'pororo'},null,null,'2026-12-02'))""", first["bootstrapToken"])
    assert late["restored"] is False
    assert late["document"] == current["document"]
    tab.reload()
    tab.evaluate(HARNESS)
    assert tab.evaluate("boot()")["bootstrapToken"] is None


def test_invalid_stored_v2_is_intact_and_does_not_fall_back_to_v1(tab):
    result = tab.evaluate("""async () => {
      const broken={schemaVersion:2,revision:7,afterSchoolSettings:null};
      await raw('state',broken,true);
      localStorage.setItem('family_dashboard_state_v1','{"theme":"tayo"}');
      const failed=await errorOf(boot);
      return {failed,stored:await raw('state'),backup:await raw('legacy-v1-backup')};
    }""")
    assert result["failed"]["code"] == "INVALID_STORED_STATE"
    assert result["stored"] == {"schemaVersion": 2, "revision": 7, "afterSchoolSettings": None}
    assert result["backup"] is None


def test_malformed_legacy_is_backed_up_with_recovery_information(tab):
    result = tab.evaluate("""async () => {
      localStorage.setItem('family_dashboard_state_v1','{broken');
      const first=await boot();
      return {first,backup:await raw('legacy-v1-backup'),again:await boot()};
    }""")
    assert result["backup"]["rawState"] == "{broken"
    assert result["first"]["recovery"] == ["INVALID_LEGACY_JSON"]
    assert result["again"]["recovery"] == result["first"]["recovery"]
    assert result["first"]["document"]["days"][TODAY]["morning"]["doneOrder"] == []


def test_mirror_conflict_metadata_is_separate_atomic_and_survives_reload(tab):
    booted = tab.evaluate("boot()")
    assert tab.evaluate("store.readMirrorMeta()") is None
    tab.evaluate("store.writeMirrorMeta({serverRevision:8,stopped:true,reason:'REVISION_CONFLICT'})")
    tab.reload()
    tab.evaluate(HARNESS)
    meta = tab.evaluate("store.readMirrorMeta()")
    assert meta == {"serverRevision": 8, "stopped": True, "reason": "REVISION_CONFLICT"}
    assert tab.evaluate("store.readState()") == booted["document"]
    assert tab.evaluate("store.writeMirrorMeta(old=>({...old,attempted:false}))")["stopped"] is True
    assert tab.evaluate("errorOf(()=>store.writeMirrorMeta({bad:new Blob(['not JSON'])}))")["code"] == "INVALID_COMMAND"
    assert tab.evaluate("store.readMirrorMeta()")["stopped"] is True
