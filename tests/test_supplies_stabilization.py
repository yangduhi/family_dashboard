"""Synthetic regressions for the supplies consumer; never contact upstream APIs."""
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import threading

import pytest
from playwright.sync_api import expect, sync_playwright

from app.server import start_server

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def supplies_board(tmp_path, viewport=(1280, 800)):
    payload = json.loads((ROOT / "tests/fixtures/supplies-today.json").read_text(encoding="utf-8"))
    html = (ROOT / "web/index.html").read_text(encoding="utf-8").replace(
        '<html ', '<html data-supplies-enabled="true" ', 1)
    server = start_server(ROOT / "web", store={"items": []}, state_file=tmp_path / "state.json", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    response = {"json": payload}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context(service_workers="block", timezone_id="America/Los_Angeles",
                                          viewport={"width": viewport[0], "height": viewport[1]})
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin)
                          else route.abort())
            context.route(origin, lambda route: route.fulfill(content_type="text/html", body=html))
            context.route(origin + "api/supplies/today", lambda route: route.fulfill(**response))
            page = context.new_page()
            page.add_init_script("""(() => {
              const originalFetch = window.fetch.bind(window);
              window.suppliesCalls = [];
              window.suppliesDeferred = [];
              window.fetch = async (url, options) => {
                if (!String(url).endsWith('/api/supplies/today')) return originalFetch(url, options);
                window.suppliesCalls.push({cache: options.cache, credentials: options.credentials,
                  redirect: options.redirect});
                const response = await originalFetch(url, options);
                const parse = response.json.bind(response);
                response.json = async () => {
                  const data = await parse();
                  if (window.delaySupplies) await new Promise(resolve => window.suppliesDeferred.push(resolve));
                  return data;
                };
                return response;
              };
            })()""")
            page.clock.install(time=datetime.fromisoformat(payload["serverNow"]))
            page.goto(origin)
            expect(page.locator("#supplies-list li")).to_have_count(1)
            page.locator("#supplies-button").click()
            yield page, response, payload
            context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def refresh(page):
    page.evaluate("window.dispatchEvent(new Event('online'))")


def test_timed_out_body_cannot_restore_cancelled_instructions(tmp_path):
    with supplies_board(tmp_path) as (page, response, payload):
        page.evaluate("window.delaySupplies = true")
        refresh(page)
        page.wait_for_function("window.suppliesDeferred.length === 1")
        page.clock.fast_forward(8100)
        expect(page.locator("#kidsnote-status-note")).to_contain_text("이전 확인 결과")
        # A timed-out JSON body must not prevent a fresh cancellation from being read.
        page.evaluate("window.delaySupplies = false")
        response["json"] = {**payload, "state": "EMPTY", "items": [],
                            "serverNow": "2026-11-20T22:00:09Z", "evaluatedAt": "2026-11-20T22:00:09Z",
                            "publishedAt": "2026-11-20T22:00:08Z"}
        refresh(page)
        expect(page.locator("#kidsnote-state")).to_have_text("준비물 없음")
        page.evaluate("window.suppliesDeferred.shift()()")
        page.wait_for_function("window.suppliesDeferred.length === 0")
        expect(page.locator("#supplies-list li")).to_have_count(0)
        expect(page.locator("#kidsnote-state")).to_have_text("준비물 없음")
        assert page.evaluate("window.suppliesCalls.length") == 3


@pytest.mark.parametrize("viewport", [(1280, 800), (390, 844)])
def test_corrections_auth_review_and_safe_memory_only_rendering(tmp_path, viewport):
    with supplies_board(tmp_path, viewport) as (page, response, payload):
        dangerous = '<img src=x onerror="window.suppliesInjected=true">'
        response["json"] = {**payload, "items": [{**payload["items"][0], "label": dangerous}]}
        refresh(page)
        expect(page.locator("#supplies-list img")).to_have_count(0)
        expect(page.locator("#supplies-list li")).to_have_count(0)
        expect(page.locator("#supplies-dialog-status")).to_contain_text("확인 필요")
        assert page.evaluate("window.suppliesInjected === undefined")
        response["json"] = {**payload, "monthlyCalendar": {"month": "2026-11", "status": "NEEDS_REVIEW", "events": [
                                {"date": "2026-11-23", "title": "합성 검토 행사", "audience": "AGE_ONE"}]}}
        refresh(page)
        expect(page.locator("#supplies-list strong")).to_have_text(payload["items"][0]["label"])
        page.screenshot(path=tmp_path / "safe-output.png")
        page.locator("#calendar-button").click()
        page.locator('#calendar-dialog button[data-date="2026-11-23"]').click()
        expect(page.locator("#calendar-detail")).to_contain_text("합성 검토 행사")
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
        # Corrected snapshots replace, rather than merge with, the old instructions.
        response["json"] = {**payload, "items": [{**payload["items"][0], "label": "합성 정정 품목"}]}
        refresh(page)
        expect(page.locator("#supplies-list strong")).to_have_text("합성 정정 품목")
        response["json"] = {**payload, "state": "NEEDS_REVIEW", "complete": False,
                            "items": [], "checkedAt": None, "publishedAt": None}
        refresh(page)
        expect(page.locator("#kidsnote-state")).to_have_text("확인 필요")
        expect(page.locator("#supplies-list li")).to_have_count(0)
        # Collector authentication must clear all private views even with leftover bulletin fields.
        response["json"] = {**response["json"], "state": "AUTH_REQUIRED", "bulletins": [{
            "kind": "INFORMATION", "status": "VERIFIED", "date": "2026-11-23",
            "sourceDate": payload["targetDate"], "title": "합성 비공개 안내", "detail": "합성 조건"}]}
        refresh(page)
        expect(page.locator("#kidsnote-state")).to_have_text("키즈노트 재인증 필요")
        expect(page.locator("#kidsnote-information-list li")).to_have_count(0)
        assert page.evaluate("""async () => {
          const marker = /합성 정정 품목|합성 비공개 안내|onerror=/;
          if ([...Object.values(localStorage), ...Object.values(sessionStorage)].some(v => marker.test(v))) return false;
          for (const {name} of await indexedDB.databases()) {
            const db = await new Promise((resolve, reject) => {
              const request = indexedDB.open(name); request.onsuccess = () => resolve(request.result);
              request.onerror = () => reject(request.error);
            });
            try {
              for (const store of db.objectStoreNames) {
                const values = await new Promise((resolve, reject) => {
                  const request = db.transaction(store).objectStore(store).getAll();
                  request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error);
                });
                if (marker.test(JSON.stringify(values))) return false;
              }
            } finally { db.close(); }
          }
          return (await caches.keys()).length === 0;
        }""")
        assert page.evaluate("window.suppliesCalls.every(c => c.cache === 'no-store' && c.credentials === 'same-origin' && c.redirect === 'manual')")
        assert page.locator("#supplies-dialog .dialog-body").evaluate("el => el.scrollWidth <= el.clientWidth")


def test_older_replica_cannot_undo_a_newer_cancellation_and_errors_recover(tmp_path):
    with supplies_board(tmp_path) as (page, response, payload):
        response["json"] = {**payload, "state": "EMPTY", "items": [],
                            "serverNow": "2026-11-20T22:00:02Z", "evaluatedAt": "2026-11-20T22:00:02Z",
                            "publishedAt": "2026-11-20T22:00:01Z"}
        refresh(page)
        expect(page.locator("#kidsnote-state")).to_have_text("준비물 없음")
        response["json"] = payload
        refresh(page)
        expect(page.locator("#kidsnote-status-note")).to_contain_text("이전 확인 결과")
        expect(page.locator("#supplies-list li")).to_have_count(0)
        for failure in ({"status": 503}, {"status": 401},
                        {"status": 200, "content_type": "text/html", "body": "synthetic gateway error"},
                        {"status": 200, "content_type": "application/json", "body": "{"}):
            response.clear()
            response.update(failure)
            refresh(page)
            if failure["status"] == 503:
                expect(page.locator("#kidsnote-status-note")).to_contain_text("이전 확인 결과")
            else:
                expect(page.locator("#kidsnote-state")).to_contain_text(
                    "가족 보드 로그인 필요" if failure["status"] == 401 else "연결 후 확인")
            expect(page.locator("#supplies-list li")).to_have_count(0)
        response.clear()
        response["json"] = {**payload, "items": [{**payload["items"][0], "label": "합성 복구 품목"}],
                            "serverNow": "2026-11-20T22:00:04Z", "evaluatedAt": "2026-11-20T22:00:04Z",
                            "publishedAt": "2026-11-20T22:00:03Z"}
        refresh(page)
        expect(page.locator("#supplies-list strong")).to_have_text("합성 복구 품목")


def test_family_shell_injection_anchors_remain_unique():
    source = (ROOT / "web/supplies.js").read_text(encoding="utf-8")
    for anchor in ('  return data.items.every(', '  const list = document.getElementById("supplies-list");',
                   '    const hasNotices = bulletins.length > 0;'):
        assert source.count(anchor) == 1
