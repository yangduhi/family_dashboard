"""A22/A23: required new assets and a real, persistent offline document.

CI needs neither Git nor a predecessor checkout. For actual released-shell evidence,
set FAMILY_DASHBOARD_OLD_WEB to an unmodified git-archive web directory. Optional
FAMILY_DASHBOARD_NEW_WEB pins a shared worktree snapshot; FAMILY_DASHBOARD_UPGRADE_DIR
receives only synthetic screenshots and sanitized assertion evidence.
"""
from datetime import datetime, timezone
import base64
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import signal
import tempfile
import threading
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error, expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 2, 8, 0, tzinfo=timezone.utc)
DAY = "2026-12-02"
GIF = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
LEGACY_KEYS = ["family_dashboard_state_v1", "family_dashboard_stamp_feedback_v1",
               "family_dashboard_stamp_celebration_day"]
AFTER = ["shoes_away", "outerwear_away", "bag_away", "wash_hands"]


def _release(directory):
    return re.search(r'const CACHE_VERSION = "([^"]+)";',
                     (directory / "sw.js").read_text(encoding="utf-8"))[1]


def _settings(page, routine=None):
    page.locator("#parent-lock-btn").focus()
    page.keyboard.down("Space")
    page.clock.fast_forward(3010)
    page.keyboard.up("Space")
    dialog = page.locator("#parent-dialog")
    expect(dialog).to_be_visible()
    if routine:
        dialog.get_by_role("tab", name={"morning": "등원", "after_school": "하원"}[routine], exact=True).click()
    return dialog


def _switch(page, routine):
    _settings(page, routine).locator("#btn-open-routine").click()
    expect(page.locator("#parent-dialog")).to_be_hidden()
    expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", routine)


def _stamp(page, step):
    card = page.locator(f'#cards-grid [data-step-id="{step}"]')
    expect(card).to_have_attribute("aria-current", "step")
    page.clock.fast_forward(350)
    card.get_by_role("button").first.click()
    expect(card).to_have_attribute("data-step-state", "done")


def _undo(page, step):
    button = page.locator(f'[data-step-id="{step}"] .undo-hold-btn')
    button.focus()
    page.keyboard.down("Space")
    page.clock.fast_forward(1510)
    page.keyboard.up("Space")
    expect(page.locator(f'[data-step-id="{step}"]')).to_have_attribute("data-step-state", "pending")


def _state(page, release):
    return page.evaluate("""async release => (await import('./routine_store.js?release='+release)).readState()""", release)


def _legacy(page):
    return page.evaluate("keys => keys.map(key => localStorage.getItem(key))", LEGACY_KEYS)


def _worker_release(page):
    return page.evaluate("""() => new Promise(resolve => {
      if (!navigator.serviceWorker.controller) return resolve(null);
      const channel = new MessageChannel();
      channel.port1.onmessage = event => { channel.port1.close(); resolve(event.data); };
      navigator.serviceWorker.controller.postMessage('family-dashboard-release', [channel.port2]);
    })""")


def _cache_inventory(page):
    return page.evaluate("""async () => {
      const result = {};
      for (const name of await caches.keys()) {
        const cache = await caches.open(name);
        result[name] = await Promise.all((await cache.keys()).map(async request => {
          const response = await cache.match(request);
          const hash = await crypto.subtle.digest('SHA-256', await response.arrayBuffer());
          return {url:request.url, sha256:[...new Uint8Array(hash)].map(b=>b.toString(16).padStart(2,'0')).join('')};
        }));
      }
      return result;
    }""")


def _screenshot(page, directory, name):
    if directory:
        page.screenshot(path=str(directory / (name + ".png")), animations="disabled")


@pytest.mark.parametrize("failed_path", ["/after_school_play.js", "/audio/ready-3.wav", "/word-pictures.png"],
                         ids=["new-module", "three-stamp-audio", "cache-write-failure"])
def test_required_new_asset_retry_and_both_modes_after_browser_restart(tmp_path, failed_path):
    new = Path(os.environ.get("FAMILY_DASHBOARD_NEW_WEB", ROOT / "web"))
    old = Path(os.environ["FAMILY_DASHBOARD_OLD_WEB"]) if os.environ.get("FAMILY_DASHBOARD_OLD_WEB") else None
    version = _release(new)
    old_version = _release(old) if old else None
    evidence = Path(os.environ["FAMILY_DASHBOARD_UPGRADE_DIR"]) if os.environ.get("FAMILY_DASHBOARD_UPGRADE_DIR") else None
    label = {".js": "module", ".wav": "audio", ".png": "cache-write"}[Path(failed_path).suffix]
    if evidence:
        evidence.mkdir(parents=True, exist_ok=True)
    report = {"scenario": label, "prestate": "real-released-shell" if old else "fresh-install-ci",
              "old_release": old_version, "new_release": version, "checks": {}, "status": "FAIL"}
    deployment = {"web": old or new, "fault": False}
    failed = threading.Event()
    requests = []

    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                          ".woff2": "font/woff2", ".wav": "audio/wav", ".svg": "image/svg+xml"}

        def __init__(self, *args):
            super().__init__(*args, directory=str(deployment["web"]))

        def log_message(self, *_):
            pass

        def do_GET(self):
            location = urlsplit(self.path)
            requests.append(location.path)
            if deployment["fault"] and location.path == failed_path:
                if label == "cache-write" and location.query == "release=" + version:
                    # A valid response which Cache.put must reject even after all downloads succeed.
                    body = (new / failed_path[1:]).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Vary", "*")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    failed.set()
                    return
                if location.query != "release=" + version:
                    return super().do_GET()
                failed.set()
                self.send_response(503)
                self.end_headers()
                return
            if location.path == "/__seed__":
                body = b"<!doctype html><title>Synthetic prestate</title>"
                content_type = "text/html"
            elif location.path.startswith("/api/"):
                body = b'{"synthetic":true}'
                content_type = "application/json"
            elif location.path == "/sw.js":
                body = (deployment["web"] / "sw.js").read_bytes()
                content_type = "text/javascript"
            else:
                return super().do_GET()
            self.send_response(404 if location.path == "/api/health" else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    manifest = json.loads(((old or new) / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "./"
    # Chromium's nested CacheStorage paths can exceed Windows MAX_PATH under pytest.
    profile_temp = tempfile.TemporaryDirectory(prefix="fd-upgrade-")
    profile = Path(profile_temp.name)
    errors = []
    context = None
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as pw:
            def launch(offline=False):
                ctx = pw.chromium.launch_persistent_context(str(profile), viewport={"width": 1280, "height": 800},
                    has_touch=True, timezone_id="Asia/Seoul", service_workers="allow", offline=offline)
                ctx.route("https://**/*", lambda route: route.abort())
                page = ctx.pages[0]
                page.set_default_timeout(10000)
                page.clock.install(time=NOW)
                page.on("pageerror", lambda error: errors.append(str(error)))
                return ctx, page

            context, page = launch()
            report["chromium"] = context.browser.version
            page.goto(origin + "__seed__")
            page.evaluate("""async ({release,day,gif}) => {
              const m = await import('./media_store.js?release='+release);
              const blob = new Blob([Uint8Array.from(atob(gif), c=>c.charCodeAt(0))], {type:'image/gif'});
              await m.putMediaItems([{id:'tayo:step1:legacy.gif',theme:'tayo',step:'step1',relPath:'legacy.gif',
                displayName:'legacy.gif',mimeType:'image/gif',blob}]);
              const raw = JSON.parse(localStorage.getItem('family_dashboard_state_v1') || '{}');
              Object.assign(raw,{theme:'tayo',childName:'Synthetic',soundEnabled:false,ttsEnabled:false,
                lastStampedDate:day,stepsCompleted:[true,false,false,false],
                customImages:{...raw.customImages,step2:'data:image/gif;base64,'+gif}});
              localStorage.setItem('family_dashboard_state_v1',JSON.stringify(raw));
              localStorage.setItem('family_dashboard_stamp_feedback_v1',JSON.stringify({finalJingle:true,reduceMotion:false}));
              localStorage.setItem('family_dashboard_stamp_celebration_day','2026-12-01');
            }""", {"release": old_version or version, "day": DAY, "gif": GIF})
            if old:
                page.goto(origin)
                expect(page.locator("#cards-grid .step-card")).to_have_count(4)
                page.wait_for_function("navigator.serviceWorker.controller !== null")
                assert _worker_release(page) == old_version
                expect(page.locator('meta[name="family-dashboard-release"]')).to_have_attribute("content", old_version)
            legacy = _legacy(page)
            # Make synthetic v1 a durable installed prestate before testing abrupt termination.
            context.close()
            context, page = launch()
            page.goto(origin if old else origin + "__seed__")
            assert _legacy(page) == legacy
            if old:
                page.wait_for_function("navigator.serviceWorker.controller !== null")
                assert _worker_release(page) == old_version
            report["checks"]["legacy_prestate_survives_browser_restart"] = True
            old_inventory = _cache_inventory(page)
            deployment.update(web=new, fault=True)
            # Wait for the worker itself. A failed first install can briefly expose
            # a registration without an active script, which cannot be updated.
            page.evaluate("""async () => {
              const r = navigator.serviceWorker.controller
                ? await (await navigator.serviceWorker.ready).update()
                : await navigator.serviceWorker.register('./sw.js',{scope:'./',updateViaCache:'none'});
              const worker = r.installing;
              if (!worker) return;
              await new Promise((resolve,reject) => {
                const timer = setTimeout(() => reject(Error('Install did not settle')), 15000);
                function changed() {
                  if (!['redundant','activated'].includes(worker.state)) return;
                  clearTimeout(timer);
                  worker.removeEventListener('statechange', changed);
                  resolve();
                }
                worker.addEventListener('statechange', changed);
                changed();
              });
            }""")
            assert failed.is_set(), "Required new asset was not requested during install"
            assert not any(name.endswith(":" + version) for name in _cache_inventory(page))
            if old:
                assert _worker_release(page) == old_version
                page.reload()
                expect(page.locator('meta[name="family-dashboard-release"]')).to_have_attribute("content", old_version)
                expect(page.locator("#shell-update")).to_be_hidden()
                assert _cache_inventory(page) == old_inventory
                assert _legacy(page) == legacy
            report["checks"]["failed_asset_keeps_old_release" if old else "failed_asset_publishes_no_cache"] = True
            deployment["fault"] = False
            page.evaluate("""async () => {
              const r = await navigator.serviceWorker.getRegistration();
              if (r?.active) await r.update();
              else await navigator.serviceWorker.register('./sw.js',{scope:'./',updateViaCache:'none'});
            }""")
            page.wait_for_function("""async version => {
              if (!navigator.serviceWorker.controller) return false;
              return new Promise(resolve => {
                const c = new MessageChannel();
                c.port1.onmessage = e => {c.port1.close();resolve(e.data===version)};
                navigator.serviceWorker.controller.postMessage('family-dashboard-release',[c.port2]);
              });
            }""", arg=version)
            if old:
                # Shells with controllerchange auto-reload advance immediately when no dialog is open.
                if page.locator('meta[name="family-dashboard-release"]').get_attribute("content") == old_version:
                    expect(page.locator("#shell-update")).to_be_visible()
                    page.locator("#shell-update").tap()
            else:
                page.goto(origin)
            expect(page.locator('meta[name="family-dashboard-release"]')).to_have_attribute("content", version)
            expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            assert _worker_release(page) == version
            state = _state(page, version)
            assert state["schemaVersion"] == 2 and state["legacyV1Imported"]
            assert state["preferences"]["childName"] == "Synthetic"
            assert state["days"][DAY]["morning"]["steps"] == {"step1":"done", "step2":"pending", "step3":"pending", "step4":"pending"}
            assert state["days"]["2026-12-01"]["morning"]["finaleClaimed"]
            assert state["days"][DAY]["after_school"]["doneOrder"] == []
            assert _legacy(page) == legacy
            assert page.evaluate("""() => new Promise((resolve,reject) => {
              const r=indexedDB.open('family_dashboard_state_v2',1);
              r.onsuccess=()=>{const db=r.result;const tx=db.transaction('documents');
                const q=tx.objectStore('documents').get('legacy-v1-backup');
                q.onsuccess=()=>resolve(q.result);tx.oncomplete=()=>db.close()};r.onerror=reject;
            })""") == dict(zip(["rawState", "rawFeedback", "celebrationDay"], legacy))
            report["checks"]["v1_untouched_and_v2_migrated"] = True

            inventory = _cache_inventory(page)
            current = next(items for name, items in inventory.items() if name.endswith(":" + version))
            expected_paths = {"/" if item["url"] == origin else urlsplit(item["url"]).path for item in current}
            for filename in ["routine_state.js", "routine_store.js", "routine_media.js", "routine_settings.js",
                             "routine_weather.js", "after_school_view.js", "after_school_play.js",
                             "local_state_sync.js", "routines.js", "audio/ready-3.wav"]:
                assert "/" + filename in expected_paths
            for item in current:
                path = urlsplit(item["url"]).path
                source = new / ("index.html" if path == "/" else path.lstrip("/"))
                assert item["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest(), path
                if source.suffix in {".js", ".css", ".svg", ".wav", ".woff2"} or source.name == "word-pictures.png":
                    assert urlsplit(item["url"]).query == "release=" + version
            report["checks"]["html_worker_cache_asset_hashes_agree"] = True
            report["cached_asset_count"] = len(current)

            _switch(page, "after_school")
            dialog = _settings(page, "after_school")
            dialog.locator('[data-theme-choice="tayo"]').click()
            expect(dialog.locator('[data-theme-choice="tayo"]')).to_have_attribute("aria-pressed", "true")
            dialog.locator('input[data-pool-step="bag_away"]').set_input_files({
                "name":"bag_away.gif", "mimeType":"image/gif", "buffer":base64.b64decode(GIF)})
            page.wait_for_function("""async release => {
              const m=await import('./routine_media.js?release='+release);
              return (await m.loadRoutineMedia({routineId:'after_school',themeId:'tayo'})).bag_away.length===1;
            }""", arg=version)
            dialog.locator("#input-child-name").fill("Synthetic After")
            dialog.locator("#input-child-name").press("Tab")
            page.wait_for_function("""async release => (await (await import('./routine_store.js?release='+release)).readState()).afterSchoolSettings.childName==='Synthetic After'""", arg=version)
            dialog.locator("#btn-coat-skip").click()
            expect(dialog.locator("#btn-coat-skip")).to_have_text("겉옷 다시 하기")
            dialog.locator("#btn-save-close").click()
            expect(dialog).to_be_hidden()
            _stamp(page, "shoes_away")
            counter = page.locator("#after-school-play .play-number").last
            counter.click()
            expect(counter).to_have_attribute("data-count", "1")
            words = page.locator("#after-school-play .play-word-name").all_text_contents()
            assert len(words) == 4
            assert _state(page, version)["days"][DAY]["after_school"]["doneOrder"] == ["shoes_away"]
            before_restart = _state(page, version)
            assert before_restart["days"][DAY]["after_school"]["steps"]["outerwear_away"] == "skipped"
            report["checks"]["after_school_state_media_settings_saved_via_ui"] = True
            # Request synthetic API payloads while controlled, and prove SW does not cache them.
            private_before = len([p for p in requests if p.startswith("/api/supplies/")])
            assert private_before == 0
            page.evaluate("""async () => {for(const path of ['api/state','api/v2/state','api/supplies/today','api/supplies/login'])
              await fetch(path,{cache:'no-store'});} """)
            assert {"/api/state", "/api/v2/state", "/api/supplies/today", "/api/supplies/login"} <= set(requests)
            assert all("/api/" not in item["url"] for values in _cache_inventory(page).values() for item in values)
            report["checks"]["public_shell_no_private_requests_and_no_api_cache"] = True
            assert not errors, errors
            browser = context.browser
            cdp = browser.new_browser_cdp_session()
            processes = cdp.send("SystemInfo.getProcessInfo")["processInfo"]
            pid = int(next(p["id"] for p in processes if p["type"] == "browser"))
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            try:
                browser.close()
            except Error:
                pass
            assert not browser.is_connected(), "Old Chromium process did not terminate"
            context = None
            report["checks"]["browser_process_force_terminated"] = True
            # All pages and the Chromium process are gone. Reopen the same disk profile offline.
            server.shutdown()
            server.server_close()
            thread.join(5)
            online_requests = len(requests)
            context, page = launch(offline=True)
            page.goto(origin, wait_until="domcontentloaded")
            expect(page).to_have_url(origin)
            assert not page.evaluate("navigator.onLine")
            expect(page.locator('meta[name="family-dashboard-release"]')).to_have_attribute("content", version)
            expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "after_school")
            expect(page.locator("#cards-grid .step-card")).to_have_count(4)
            assert _worker_release(page) == version
            counter = page.locator("#after-school-play .play-number").last
            expect(counter).to_have_attribute("data-count", "1")
            assert page.locator("#after-school-play .play-word-name").all_text_contents() == words
            counter.click()
            expect(counter).to_have_attribute("data-count", "2")
            report["checks"]["offline_daily_play_restores_and_accepts_input"] = True
            assert _state(page, version) == before_restart
            expect(page.locator("#cards-grid .final-celebration")).to_have_count(0)
            _screenshot(page, evidence, label + "-offline-after-restored")

            # Switch in the new offline document using actual parent UI; both modes remain usable.
            _switch(page, "morning")
            expect(page.locator("html")).to_have_attribute("data-theme", "tayo")
            expect(page.locator('[data-step-id="step1"]')).to_have_attribute("data-step-state", "done")
            legacy_image = page.locator('[data-step-id="step1"] .step-art img')
            expect(legacy_image).to_have_attribute("src", re.compile(r"^data:image/png"))
            assert legacy_image.evaluate("i=>i.complete&&i.naturalWidth===1&&i.naturalHeight===1")
            assert page.evaluate("""async release => {
              const pool=await (await import('./media_store.js?release='+release)).loadMediaPoolByTheme();
              const item=pool.tayo.step1.find(item=>item.id==='tayo:step1:legacy.gif');
              return btoa(String.fromCharCode(...new Uint8Array(await item.blob.arrayBuffer())));
            }""", version) == GIF
            dialog = _settings(page, "morning")
            expect(dialog.locator("#input-child-name")).to_have_value("Synthetic")
            dialog.locator("#btn-close-dialog").click()
            for step in ["step2", "step3", "step4"]:
                _stamp(page, step)
            assert _state(page, version)["days"][DAY]["morning"]["finaleClaimed"]
            _screenshot(page, evidence, label + "-offline-morning-complete")
            _switch(page, "after_school")
            dialog = _settings(page, "after_school")
            expect(dialog.locator("#input-child-name")).to_have_value("Synthetic After")
            dialog.locator("#btn-close-dialog").click()
            expect(page.locator('[data-step-id="outerwear_away"]')).to_have_attribute("data-step-state", "skipped")
            expect(page.locator('[data-step-id="bag_away"] img[src^="blob:"]')).to_be_visible()
            assert page.locator('[data-step-id="bag_away"] img[src^="blob:"]').evaluate("i=>i.complete&&i.naturalWidth>0")
            _stamp(page, "bag_away")
            _stamp(page, "wash_hands")
            expect(page.locator("#after-school-status")).to_contain_text("3개 완료 · 1개 생략")
            expect(page.locator("#cards-grid .final-celebration")).to_have_count(3)
            _screenshot(page, evidence, label + "-offline-after-complete")
            _undo(page, "wash_hands")
            _stamp(page, "wash_hands")
            expect(page.locator("#cards-grid .final-celebration")).to_have_count(0)
            assert _state(page, version)["days"][DAY]["after_school"]["finaleClaimed"]
            assert _legacy(page) == legacy
            assert len(requests) == online_requests, "Offline restart/operations reached the HTTP server"
            assert all("/api/" not in item["url"] for values in _cache_inventory(page).values() for item in values)
            assert not errors, errors
            report["checks"].update(offline_new_document_both_modes_ui=True, offline_custom_media_both_modes=True,
                                     finale_claim_survives_undo=True, offline_no_network_or_api_cache=True,
                                     offline_http_server_stopped=True)
            report["status"] = "PASS"
    finally:
        if context:
            try:
                context.close()
            except Error:
                # sync_playwright already tears down the process on an assertion failure.
                pass
        server.shutdown()
        server.server_close()
        thread.join(5)
        profile_temp.cleanup()
        if evidence:
            report["pageerror_count"] = len(errors)
            (evidence / (label + "-result.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
