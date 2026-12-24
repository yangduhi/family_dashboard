from __future__ import annotations

import base64
import json
import math
import re
import threading
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from app.server import start_server

TINY_GIF_BYTES = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)

MOCK_FORECAST_JSON = {
    "current": {"temperature_2m": 9.2, "weather_code": 1},
    "daily": {"temperature_2m_min": [5.0], "temperature_2m_max": [14.0]},
    "hourly": {
        "time": [
            "2026-11-19T07:00",
            "2026-11-19T08:00",
            "2026-11-19T09:00",
            "2026-11-19T12:00",
            "2026-11-19T15:00",
            "2026-11-19T18:00",
        ],
        "temperature_2m": [6.0, 7.5, 9.0, 13.0, 14.0, 10.5],
        "precipitation_probability": [0, 10, 10, 20, 10, 0],
    },
}

MOCK_AIR_JSON = {
    "current": {"pm10": 18.0, "pm2_5": 9.0},
}


@contextmanager
def dashboard_server(state_file: Path):
    web = Path(__file__).resolve().parents[1] / "web"
    with start_server(web, state_file=state_file) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.025}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


def _read_v2_document(page, key="state", *, after_revision=None):
    """Read the committed document, never the preserved v1 migration input."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        value = page.evaluate(
            """async key => {
          if (!(await indexedDB.databases()).some(db => db.name === 'family_dashboard_state_v2')) return false;
          return new Promise((resolve, reject) => {
            const opening = indexedDB.open('family_dashboard_state_v2');
            opening.onerror = () => reject(opening.error);
            opening.onsuccess = () => {
                const db = opening.result;
                if (!db.objectStoreNames.contains('documents')) { db.close(); resolve(false); return; }
                const transaction = db.transaction('documents', 'readonly');
                const request = transaction.objectStore('documents').get(key);
                transaction.oncomplete = () => {
                    db.close();
                    const value = request.result;
                    resolve(value || false);
                };
                transaction.onabort = () => { db.close(); reject(transaction.error); };
            };
          });
            }""", key,
        )
        if value and (after_revision is None or value["revision"] > after_revision):
            return value
        page.wait_for_timeout(20)
    raise AssertionError(f"V2 documents/{key} did not reach revision after {after_revision}")


def _expect_pool_counts(page, counts):
    expect(page.locator(".media-pool-card h4")).to_have_text([
        re.compile(rf".+ · {count}개$") for count in counts
    ])


def _open_parent_dialog_by_touch(page) -> None:
    lock_btn = page.locator("#parent-lock-btn")
    dialog = page.locator("#parent-dialog")
    lock_box = lock_btn.bounding_box()
    assert lock_box is not None
    lx = lock_box["x"] + lock_box["width"] / 2
    ly = lock_box["y"] + lock_box["height"] / 2

    lock_btn.evaluate(
        """(el, {x, y}) => {
            el.dispatchEvent(new PointerEvent('pointerdown', {
                bubbles: true, cancelable: true, pointerId: 9, pointerType: 'touch',
                button: 0, clientX: x, clientY: y
            }));
        }""",
        {"x": lx, "y": ly},
    )
    expect(dialog).to_have_attribute("open", "", timeout=6000)

    # Release the opening pointer on #parent-dialog (where backdrop listener lives)
    dialog.evaluate(
        """(el, {x, y}) => {
            el.dispatchEvent(new PointerEvent('pointerup', {
                bubbles: true, cancelable: true, pointerId: 9, pointerType: 'touch',
                button: 0, clientX: x, clientY: y
            }));
        }""",
        {"x": lx, "y": ly},
    )
    expect(dialog).to_have_attribute("open", "")


def _check_clock_touch(page, trigger, dialog):
    touch = page.context.new_cdp_session(page)
    box = trigger.bounding_box()
    point = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2, "id": 1}

    def send(kind, *points):
        touch.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": list(points)})

    for interruption in ("short", "cancel", "leave", "second finger", "blur", "resize", "hidden"):
        send("touchStart", point)
        page.clock.run_for(100)
        if interruption == "short":
            send("touchEnd")
        elif interruption == "cancel":
            send("touchCancel")
        elif interruption == "leave":
            send("touchMove", {**point, "x": box["x"] + box["width"] + 35})
        elif interruption == "second finger":
            send("touchStart", point, {**point, "x": point["x"] + 12, "id": 2})
        elif interruption == "blur":
            page.evaluate("window.dispatchEvent(new Event('blur'))")
        elif interruption == "resize":
            page.evaluate("window.dispatchEvent(new Event('resize'))")
        else:
            page.evaluate("""() => {
              Object.defineProperty(document, 'hidden', { configurable: true, value: true });
              Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
        page.clock.run_for(700)
        expect(dialog).to_be_hidden()
        if interruption not in ("short", "cancel"):
            send("touchEnd")
        if interruption == "hidden":
            page.evaluate("""() => {
              delete document.hidden; delete document.visibilityState;
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
        expect(dialog).to_be_hidden()

    send("touchStart", point)
    page.clock.run_for(649)
    expect(dialog).to_be_hidden()
    page.clock.run_for(1)
    expect(dialog).to_be_visible()
    send("touchEnd")
    expect(dialog).to_be_visible()
    touch.detach()


def _check_expanded_clock(page, face, dialog):
    rect = face.bounding_box()
    width, height = page.viewport_size["width"], page.viewport_size["height"]
    assert abs(rect["width"] - rect["height"]) <= 1
    assert min(width, height) * 0.5 < rect["width"] <= min(width, height)
    assert 0 <= rect["x"] and rect["x"] + rect["width"] <= width + 1
    assert 0 <= rect["y"] and rect["y"] + rect["height"] <= height + 1
    cx, cy = rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2
    close = dialog.get_by_role("button", name="닫기", exact=True)
    expect(close).to_be_in_viewport(ratio=1)
    close_box = close.bounding_box()
    assert min(close_box["width"], close_box["height"]) >= 44
    boxes = [close_box]
    numbers = face.locator(".clock-number")
    expect(numbers).to_have_text([str(i) for i in range(1, 13)])
    for hour, number in enumerate(numbers.all(), 1):
        box = number.bounding_box()
        x, y = box["x"] + box["width"] / 2 - cx, box["y"] + box["height"] / 2 - cy
        angle = math.radians(30 * hour)
        radius = math.hypot(x, y)
        assert rect["width"] * .33 < radius < rect["width"] * .48
        assert abs(x / radius - math.sin(angle)) < .04 and abs(y / radius + math.cos(angle)) < .04
        assert rect["x"] <= box["x"] and box["x"] + box["width"] <= rect["x"] + rect["width"]
        assert rect["y"] <= box["y"] and box["y"] + box["height"] <= rect["y"] + rect["height"]
        for other in boxes:
            assert (box["x"] >= other["x"] + other["width"] or other["x"] >= box["x"] + box["width"]
                    or box["y"] >= other["y"] + other["height"] or other["y"] >= box["y"] + box["height"]), hour
        boxes.append(box)

    lengths = []
    for name in ("hour", "minute", "second"):
        hand = face.locator(".clock-" + name)
        length, degrees = hand.evaluate("el => [el.offsetHeight, parseFloat(getComputedStyle(el).rotate)]")
        lengths.append(length)
        box = hand.bounding_box()
        angle = math.radians(degrees)
        assert abs(box["x"] + box["width"] / 2 - cx - length * math.sin(angle) / 2) < 2
        assert abs(box["y"] + box["height"] / 2 - cy + length * math.cos(angle) / 2) < 2
    assert 0 < lengths[0] < lengths[1] <= lengths[2] < rect["height"] / 2


def test_clock_expansion_gestures_focus_art_and_layout(tmp_path: Path) -> None:
    with dashboard_server(tmp_path / "state.json") as base_url:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for theme in ("babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot"):
                page = browser.new_page(viewport={"width": 1280, "height": 800}, has_touch=True, timezone_id="Asia/Seoul")
                page.route("https://**/*", lambda route: route.abort())
                page.route("**/api/v2/state", lambda route: route.fulfill(status=404))
                custom = "data:image/png;base64," + base64.b64encode(TINY_PNG_BYTES).decode()
                # A previous release stored SVG uploads in all three mascot slots.
                # The active PNG and unrelated SVG stamps must survive startup recovery.
                legacy = "data:image/svg+xml;base64,PHN2Zy8+"
                other = "pororo" if theme == "babyshark" else "babyshark"
                seed = {"theme": theme, "customImages": {f"mascot_{theme}": custom,
                        f"mascot_{other}": legacy, "mascot": legacy, "stamp": legacy}}
                page.add_init_script(f"localStorage.setItem('family_dashboard_state_v1', JSON.stringify({json.dumps(seed)}))")
                page.clock.install(time=datetime(2026, 11, 23, 1, 8, tzinfo=timezone.utc))
                page.clock.pause_at(datetime(2026, 11, 23, 1, 9, tzinfo=timezone.utc))
                page.goto(base_url)
                expect(page.locator("html")).to_have_attribute("data-theme", theme)
                assert page.evaluate("JSON.parse(localStorage.getItem('family_dashboard_state_v1'))") == seed
                saved = _read_v2_document(page)["preferences"]["customImages"]
                assert saved["mascot"] is None and saved[f"mascot_{other}"] is None
                assert saved[f"mascot_{theme}"] == custom and saved["stamp"] == legacy
                face, trigger, dialog = [page.locator("#" + id_) for id_ in ("clock-face", "clock-expand", "clock-dialog")]
                expect(trigger).to_have_accessible_name("시계 크게 보기")
                expect(trigger).to_have_attribute("aria-haspopup", "dialog")
                expect(trigger).to_have_attribute("aria-controls", "clock-dialog")
                original = face.element_handle()
                assert trigger.evaluate("(el, face) => el.tagName === 'BUTTON' && el.parentElement === face.parentElement", original)
                expect(face).to_have_attribute("role", "img")
                if theme == "babyshark":
                    countdown = page.locator("#countdown-value")
                    text_node = countdown.evaluate_handle("el => el.firstChild")
                    page.clock.run_for(1000)
                    assert countdown.evaluate("(el, node) => el.firstChild === node", text_node)
                    page.clock.fast_forward(60_000)
                    expect(face).to_have_attribute("aria-label", "현재 시각 오전 10:10")
                    text_node.dispose()
                    page.evaluate("""() => {
                      Element.prototype.requestFullscreen = async () => {
                        window.clockFullscreenDenied = true;
                        throw new DOMException('Denied', 'NotAllowedError');
                      };
                    }""")
                page.evaluate("""() => {
                    const set = window.setInterval;
                    window.newClockIntervals = 0;
                    window.setInterval = (...args) => {
                        if (args[1] === 1000) window.newClockIntervals++;
                        return set(...args);
                    };
                }""")
                for width, height in [(1280, 800), (800, 1280), (390, 844)]:
                    page.set_viewport_size({"width": width, "height": height})
                    page.clock.run_for(50)
                    expect(face.locator("#header-mascot img")).to_have_attribute("src", custom)
                    box = trigger.bounding_box()
                    assert min(box["width"], box["height"]) >= 44
                    already_fullscreen = theme == "pororo" and width == 390
                    if already_fullscreen:
                        page.evaluate("document.documentElement.requestFullscreen()")
                    if theme == "babyshark" and width == 1280:
                        _check_clock_touch(page, trigger, dialog)
                    else:
                        trigger.press("Space" if width == 800 else "Enter")
                    expect(dialog).to_be_visible()
                    assert dialog.evaluate("(el, face) => el.contains(face) && document.querySelectorAll('#clock-face').length === 1", original)
                    close = dialog.get_by_role("button", name="닫기", exact=True)
                    expect(close).to_be_focused()
                    if theme == "babyshark":
                        assert page.evaluate("window.clockFullscreenDenied && !document.fullscreenElement")
                    else:
                        page.wait_for_function("document.fullscreenElement === document.documentElement")
                    assert dialog.bounding_box() == {"x": 0, "y": 0, "width": width, "height": height}
                    art = dialog.locator("#header-mascot img")
                    expect(art).to_be_visible()
                    expect(art).to_have_attribute("src", custom)
                    assert art.evaluate("async el => { await el.decode(); return el.naturalWidth > 0; }")
                    background = {
                        "babyshark": "rgb(254, 215, 25)", "pororo": "rgb(0, 126, 198)",
                        "tayo": "rgb(128, 172, 250)", "numberblocks": "rgb(255, 189, 173)",
                        "numberblocks610": "rgb(214, 195, 255)",
                        "carbot": "rgb(255, 216, 199)",
                    }[theme]
                    expect(dialog).to_have_css("background-color", background)
                    assert "drop-shadow" in art.evaluate("el => getComputedStyle(el).filter")
                    before = face.locator(".clock-second").evaluate("el => getComputedStyle(el).rotate")
                    page.clock.run_for(1000)
                    assert face.locator(".clock-second").evaluate("el => getComputedStyle(el).rotate") != before
                    _check_expanded_clock(page, face, dialog)
                    if width == 1280:
                        close.tap()
                    elif width == 800:
                        page.evaluate("history.back()")
                    else:
                        close.press("Escape")
                    expect(dialog).to_be_hidden()
                    page.clock.run_for(50)
                    expect(trigger).to_be_focused()
                    expect(page.locator(".clock-zone #clock-home > #clock-face")).to_have_count(1)
                    assert face.evaluate("(el, original) => el === original", original)
                    expect(face.locator("#header-mascot img")).to_have_attribute("src", custom)
                    page.wait_for_function("!history.state?.expandedClock")
                    if already_fullscreen:
                        assert page.evaluate("document.fullscreenElement === document.documentElement")
                        page.evaluate("document.exitFullscreen()")
                    page.wait_for_function("!document.fullscreenElement")
                assert page.evaluate("window.newClockIntervals") == 0
                page.close()
            browser.close()


def test_browser_child_lock_touch_holds_and_theme_persistence(tmp_path: Path) -> None:
    zip_path = tmp_path / "sample_pack.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("아기상어/등원준비/01_breakfast.gif", TINY_GIF_BYTES, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("뽀로로/등원준비/01_breakfast.gif", TINY_GIF_BYTES, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("뽀로로/등원준비/02_wash_brush.gif", TINY_GIF_BYTES, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("pororo_morning_60/poster/pororo/bag_01.png", TINY_PNG_BYTES, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("posters/daddy_shark_pack_bag_v01.png", TINY_PNG_BYTES, compress_type=zipfile.ZIP_DEFLATED)

    slot_png_path = tmp_path / "custom_wash.png"
    slot_png_path.write_bytes(TINY_PNG_BYTES)

    console_errors: list[str] = []
    page_errors: list[str] = []
    weather_urls: list[str] = []

    with dashboard_server(tmp_path / "dashboard_state.json") as base_url:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                has_touch=True,
                service_workers="block",
            )
            # Pre-seed legacy location ('seoul') and stale weather cache to verify auto-migration
            context.add_init_script(
                """(() => {
                    if (!sessionStorage.getItem('seeded_legacy_once')) {
                        sessionStorage.setItem('seeded_legacy_once', '1');
                        localStorage.setItem('family_dashboard_state_v1', JSON.stringify({
                            theme: 'babyshark',
                            childName: '우리 딸',
                            schoolLabel: '어린이집',
                            departureTime: '08:50',
                            prepStartTime: '07:50',
                            stepsCompleted: [false, false, false, false],
                            lastStampedDate: '2026-11-18',
                            location: { id: 'seoul', name: '서울 중구', lat: 37.5665, lon: 126.978 }
                        }));
                        sessionStorage.setItem('test-original-v1', localStorage.getItem('family_dashboard_state_v1'));
                        localStorage.setItem('family_dashboard_weather_cache_v1', JSON.stringify({
                            locationId: 'seoul',
                            tempC: -99,
                            minTempC: -99,
                            maxTempC: -99,
                            weatherCode: 0,
                            pm10: 10,
                            pm25: 5,
                            precipProb: 0,
                            hourly: [],
                            offline: false
                        }));
                    }
                })()"""
            )
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            def _mock_open_meteo(route) -> None:
                url = route.request.url
                weather_urls.append(url)
                now = datetime.now(timezone(timedelta(hours=9)))
                today = now.date().isoformat()
                payload = {"current": {**MOCK_AIR_JSON["current"], "time": now.strftime("%Y-%m-%dT%H:%M")}}
                if "air-quality-api" not in url:
                    payload = {
                        "current": {**MOCK_FORECAST_JSON["current"], "time": now.strftime("%Y-%m-%dT%H:%M")},
                        "daily": {**MOCK_FORECAST_JSON["daily"], "time": [today]},
                        "hourly": {**MOCK_FORECAST_JSON["hourly"], "time": [
                            today + entry[10:] for entry in MOCK_FORECAST_JSON["hourly"]["time"]
                        ]},
                    }
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(payload),
                )

            page.route("**/*open-meteo.com/**", _mock_open_meteo)

            page.route("https://cdn.jsdelivr.net/**", lambda route: route.fulfill(content_type="text/css", body=""))
            page.goto(base_url, wait_until="domcontentloaded")
            expect(page.locator("#weather-temp")).to_have_text("9°")
            expect(page.locator("#weather-cond")).not_to_contain_text("상일동")
            expect(page.locator("#cheer-bubble")).to_contain_text("친구야")
            expect(page.locator("#daycare-icon svg")).to_contain_text("어린이집")
            assert any("latitude=37.5566&longitude=127.1654" in u for u in weather_urls), weather_urls

            cards = page.locator(".step-card")
            expect(cards).to_have_count(4)
            card0 = cards.nth(0)
            card1 = cards.nth(1)
            expect(card0).to_have_class(re.compile(r"\bis-active\b"))
            assert float(card0.evaluate("el => getComputedStyle(el).opacity")) == 1.0
            assert float(card1.evaluate("el => getComputedStyle(el).opacity")) == 1.0
            assert float(card1.locator(".step-art").evaluate("el => getComputedStyle(el).opacity")) < 0.6

            # 1. Child lock: locked cards 2..4 have pointer-events: none and ignore taps
            for idx in (1, 2, 3):
                locked_card = cards.nth(idx)
                pointer_events = locked_card.evaluate("el => getComputedStyle(el).pointerEvents")
                assert pointer_events == "none"
                box = locked_card.bounding_box()
                assert box is not None
                page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

            expect(card0).to_have_class(re.compile(r"\bis-active\b"))
            expect(page.locator(".step-card.is-done")).to_have_count(0)

            # 2. Tap active step 1 CTA -> step 1 becomes done, step 2 becomes active
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                card0.locator(".stamp-cta-btn").click()

            expect(card0).to_have_class(re.compile(r"\bis-done\b"))
            expect(card1).to_have_class(re.compile(r"\bis-active\b"))

            # 3. Regression (8e8690f): 1.5s undo hold release must NOT re-stamp step 1
            undo_btn = card0.locator(".undo-hold-btn")
            expect(undo_btn).to_be_visible()
            undo_box = undo_btn.bounding_box()
            assert undo_box is not None
            ux = undo_box["x"] + undo_box["width"] / 2
            uy = undo_box["y"] + undo_box["height"] / 2

            undo_btn.evaluate(
                """(el, {x, y}) => {
                    el.dispatchEvent(new PointerEvent('pointerdown', {
                        bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch',
                        button: 0, clientX: x, clientY: y
                    }));
                }""",
                {"x": ux, "y": uy},
            )

            expect(card0).to_have_class(re.compile(r"\bis-active\b"), timeout=5000)
            new_cta = card0.locator(".stamp-cta-btn")
            expect(new_cta).to_be_visible()
            new_cta.evaluate(
                """(el, {x, y}) => {
                    el.dispatchEvent(new PointerEvent('pointerup', {
                        bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch',
                        button: 0, clientX: x, clientY: y
                    }));
                    el.dispatchEvent(new PointerEvent('click', {
                        bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch',
                        button: 0, clientX: x, clientY: y
                    }));
                }""",
                {"x": ux, "y": uy},
            )
            expect(card0).to_have_class(re.compile(r"\bis-active\b"))
            expect(page.locator(".step-card.is-done")).to_have_count(0)

            # 4. Regression (8e8690f): 3s parent hold release keeps dialog open,
            #    fixed location badge shown, ZIP & slot IndexedDB upload works
            _open_parent_dialog_by_touch(page)
            dialog = page.locator("#parent-dialog")
            expect(page.locator("#select-location")).to_have_count(0)
            expect(page.locator("#fixed-location-badge")).to_contain_text("서울 강동구 상일동")

            # Batch ZIP import (1 babyshark, 2 pororo; poster PNG skipped)
            page.locator("#input-batch-media").set_input_files(str(zip_path))
            expect(page.locator("#media-pool-status")).to_have_text("3개 저장 · 미분류 2개", timeout=5000)
            _expect_pool_counts(page, [1, 0, 0, 0])

            # Direct slot multi-file upload (arbitrary filename without step keyword)
            page.locator('input[data-pool-step="step2"]').set_input_files(str(slot_png_path))
            expect(page.locator(".media-pool-card").nth(1)).to_contain_text("1개", timeout=5000)

            # Babyshark only has 1 item per step -> reroll status warns clearly instead of pretending it changed
            page.locator("#btn-reroll-media").click()
            expect(page.locator("#media-pool-status")).to_contain_text("단계별로 1개만 있어 바꿀 다른 그림이 없습니다")

            # With two choices, the visible card changes unless a fixed picture overrides it.
            page.locator('input[data-pool-step="step1"]').set_input_files(
                {"name": "second_breakfast.gif", "mimeType": "image/gif", "buffer": TINY_GIF_BYTES}
            )
            _expect_pool_counts(page, [2, 1, 0, 0])
            before_reroll = _read_v2_document(page)
            day = page.evaluate("new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Seoul'}).format(new Date())")
            previous = before_reroll["days"][day]["morning"]["mediaSelectionByTheme"]["babyshark"]["step1"]
            page.locator("#btn-reroll-media").click()
            rerolled = _read_v2_document(page, after_revision=before_reroll["revision"])
            assert rerolled["days"][day]["morning"]["mediaSelectionByTheme"]["babyshark"]["step1"] != previous

            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('input[data-custom-slot="step1"]').set_input_files(str(slot_png_path))
            page.locator("#btn-reroll-media").click()
            expect(page.locator("#media-pool-status")).to_contain_text("섹션 6 고정 그림")
            expect(card0.locator(".step-art img")).to_have_attribute("src", re.compile(r"^data:image/png"))
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('[data-reset-custom-slot="step1"]').click()

            # Section 6 direct GIF upload with empty MIME preserves data:image/gif (never flattened to JPEG)
            empty_mime_gif = tmp_path / "direct_slot.gif"
            empty_mime_gif.write_bytes(TINY_GIF_BYTES)
            page.locator("#other-theme-custom-media summary").click()
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('input[data-custom-slot="mascot"]').set_input_files(
                    {
                        "name": "direct_slot.gif",
                        "mimeType": "",
                        "buffer": TINY_GIF_BYTES,
                    }
                )
            saved_mascot = _read_v2_document(page)["preferences"]["customImages"]["mascot"]
            assert saved_mascot.startswith("data:image/gif;base64,"), saved_mascot

            # Close dialog via fresh backdrop pointer press (control check)
            dialog.evaluate(
                """(el) => {
                    el.dispatchEvent(new PointerEvent('pointerdown', {
                        bubbles: true, cancelable: true, pointerId: 10, pointerType: 'touch',
                        button: 0, clientX: 5, clientY: 5
                    }));
                    el.dispatchEvent(new PointerEvent('pointerup', {
                        bubbles: true, cancelable: true, pointerId: 10, pointerType: 'touch',
                        button: 0, clientX: 5, clientY: 5
                    }));
                }"""
            )
            expect(dialog).not_to_have_attribute("open", "")

            # The completed GIF gets a poster. The queued static PNG keeps the same URL when activated.
            card0_img = card0.locator(".step-art img")
            card1_img = card1.locator(".step-art img")
            expect(card0_img).to_have_attribute("src", re.compile(r"^blob:"))
            expect(card1_img).to_have_attribute("src", re.compile(r"^blob:"))
            second_url = card1_img.get_attribute("src")

            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                card0.locator(".stamp-cta-btn").click()

            expect(card0).to_have_class(re.compile(r"\bis-done\b"))
            expect(card0_img).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(card1_img).to_have_attribute("src", second_url)

            # Re-open parent settings, switch theme to pororo, verify pool switches & persists across reload
            _open_parent_dialog_by_touch(page)
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                dialog.locator('[data-theme-choice="pororo"]').click()
            expect(page.locator("html")).to_have_attribute("data-theme", "pororo")
            expect(page.locator("#media-pool-theme-label")).to_contain_text("뽀로로")
            expect(card0_img).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(card1_img).to_have_attribute("src", re.compile(r"^blob:"))
            expect(cards.nth(2).locator(".step-art svg")).to_have_count(1)

            page.locator("#btn-save-close").click()
            expect(dialog).not_to_have_attribute("open", "")

            page.reload(wait_until="domcontentloaded")
            expect(page.locator("html")).to_have_attribute("data-theme", "pororo")
            expect(page.locator("#weather-cond")).not_to_contain_text("상일동")
            expect(cards.nth(0).locator(".step-art img")).to_have_attribute("src", re.compile(r"^data:image/png;"), timeout=5000)
            expect(cards.nth(1).locator(".step-art img")).to_have_attribute("src", re.compile(r"^blob:"), timeout=5000)
            raw_v1 = page.evaluate("localStorage.getItem('family_dashboard_state_v1')")
            assert raw_v1 == page.evaluate("sessionStorage.getItem('test-original-v1')")
            assert _read_v2_document(page, "legacy-v1-backup")["rawState"] == raw_v1
            legacy = json.loads(raw_v1)
            assert legacy["childName"] == "우리 딸"
            assert legacy["location"]["id"] == "seoul"
            assert legacy["stepsCompleted"] == [False] * 4
            assert legacy["lastStampedDate"] == "2026-11-18"
            current = _read_v2_document(page)
            assert current["preferences"]["childName"] == "친구야"
            assert current["preferences"]["location"]["id"] == "gangdong-sangil"

            context.close()
            browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert page_errors == [], f"Unexpected browser page errors: {page_errors}"


def test_browser_broken_image_falls_back_to_svg(tmp_path: Path) -> None:
    with dashboard_server(tmp_path / "dashboard_state.json") as base_url:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                has_touch=True,
                service_workers="block",
            )
            context.add_init_script(
                """(() => {
                    localStorage.setItem('family_dashboard_state_v1', JSON.stringify({
                        theme: 'babyshark',
                        stepsCompleted: [false, false, false, false],
                        lastStampedDate: '2026-11-19',
                        customImages: {
                            mascot: null,
                            stamp: null,
                            step1: null,
                            step2: null,
                            step3: './missing-asset-for-fallback-test.gif',
                            step4: null
                        }
                    }));
                })()"""
            )
            page = context.new_page()
            page.route("**/*open-meteo.com/**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(MOCK_FORECAST_JSON)))
            page.route("**/missing-asset-for-fallback-test.gif", lambda r: r.abort())
            page.route("https://cdn.jsdelivr.net/**", lambda route: route.fulfill(content_type="text/css", body=""))

            page.goto(base_url, wait_until="domcontentloaded")
            step3_art = page.locator(".step-card").nth(2).locator(".step-art")
            expect(step3_art.locator("svg")).to_have_count(1, timeout=5000)
            expect(step3_art.locator("img")).to_have_count(0)

            context.close()
            browser.close()


def test_browser_theme_mascots_and_generated_stamp(tmp_path: Path) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []

    with dashboard_server(tmp_path / "dashboard_state.json") as base_url:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                has_touch=True,
                service_workers="block",
            )
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route(
                "**/*open-meteo.com/**",
                lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(MOCK_FORECAST_JSON)),
            )

            page.route("https://cdn.jsdelivr.net/**", lambda route: route.fulfill(content_type="text/css", body=""))
            page.goto(base_url, wait_until="domcontentloaded")
            _open_parent_dialog_by_touch(page)

            # 1. Register common mascot first + babyshark-specific mascot
            page.locator("#other-theme-custom-media summary").click()
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('input[data-custom-slot="mascot"]').set_input_files(
                    {"name": "common.png", "mimeType": "image/png", "buffer": TINY_PNG_BYTES}
                )
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('input[data-custom-slot="mascot_babyshark"]').set_input_files(
                    {"name": "shark.gif", "mimeType": "image/gif", "buffer": TINY_GIF_BYTES}
                )

            # Verify all 3 mascot slots reflect babyshark-specific GIF
            expect(page.locator("#header-mascot img")).to_have_attribute("src", re.compile(r"^data:image/gif;"))
            expect(page.locator("#track-mascot img")).to_have_attribute("src", re.compile(r"^data:image/gif;"))
            expect(page.locator(".step-card.is-active .mini-mascot img")).to_have_attribute(
                "src", re.compile(r"^data:image/gif;")
            )

            # The clock uses the built-in Pororo until a theme-specific mascot is uploaded.
            dialog = page.locator("#parent-dialog")
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                dialog.locator('[data-theme-choice="pororo"]').click()
            expect(page.locator('#header-mascot svg circle[stroke="#ff7043"]')).to_have_count(2)
            expect(page.locator("#track-mascot img")).to_have_attribute("src", re.compile(r"^data:image/png;"))

            # Register the Pororo mascot for all three theme-specific slots.
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('input[data-custom-slot="mascot_pororo"]').set_input_files(
                    {"name": "pororo.png", "mimeType": "image/png", "buffer": TINY_PNG_BYTES}
                )
            expect(page.locator("#header-mascot img")).to_have_attribute("alt", "뽀로로")
            expect(page.locator("#header-mascot img")).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(page.locator("#track-mascot img")).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(page.locator(".step-card.is-active .mini-mascot img")).to_have_attribute(
                "src", re.compile(r"^data:image/png;")
            )

            # Reset babyshark-specific slot -> pororo-specific & common mascot stay preserved
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator('button[data-reset-custom-slot="mascot_babyshark"]').click()

            stored_imgs = _read_v2_document(page)["preferences"]["customImages"]
            assert stored_imgs["mascot_babyshark"] is None
            assert stored_imgs["mascot_pororo"].startswith("data:image/png;")
            assert stored_imgs["mascot"].startswith("data:image/png;")
            expect(page.locator("#header-mascot img")).to_have_attribute("alt", "뽀로로")

            page.locator("#btn-save-close").click()
            expect(dialog).not_to_have_attribute("open", "")

            # 3. Stamp card 1 -> generated stamp badge frames the theme mascot PNG
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                page.locator(".step-card").nth(0).locator(".stamp-cta-btn").click()

            stamp_img = page.locator(".step-card").nth(0).locator(".stamp-generated img")
            expect(stamp_img).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(page.locator(".step-card").nth(0).locator(".stamp-generated-banner")).to_have_text("대장 도장 쾅!")

            # 4. Reload persists pororo mascot & generated stamp
            page.reload(wait_until="domcontentloaded")
            expect(page.locator("html")).to_have_attribute("data-theme", "pororo")
            expect(page.locator("#header-mascot img")).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(page.locator("#track-mascot img")).to_have_attribute("src", re.compile(r"^data:image/png;"))
            expect(page.locator(".step-card").nth(0).locator(".stamp-generated img")).to_have_attribute(
                "src", re.compile(r"^data:image/png;")
            )

            context.close()
            browser.close()

    assert console_errors == [], f"Unexpected browser console errors: {console_errors}"
    assert page_errors == [], f"Unexpected browser page errors: {page_errors}"


@pytest.mark.parametrize(
    ("theme", "theme_name", "theme_color", "stamp_title", "entries"),
    [
        (
            "tayo", "타요 친구들", "#0755ba", "출발 도장!",
            ("타요/01_아침먹기/a.gif", "로기/02_세수양치/b.gif", "Lani/03_dress/c.gif", "Gani/04_bag/d.gif"),
        ),
        (
            "numberblocks", "넘버블록스 1~5", "#a92342", "숫자 도장!",
            (
                "numberblocks/01_아침먹기/a.gif", "넘버 블록스/02_세수양치/b.gif",
                "Number-Blocks/03_dress/c.gif", "number_blocks/04_bag/d.gif",
            ),
        ),
        (
            "numberblocks610", "넘버블록스 6~10", "#622da8", "숫자 도장!",
            (
                "numberblocks610/01_아침먹기/a.gif", "넘버블록스 6~10/02_세수양치/b.gif",
                "Number-Blocks-6-10/03_dress/c.gif", "numberblocks_6_10/04_bag/d.gif",
            ),
        ),
        (
            "carbot", "카봇", "#c83e14", "출동 도장!",
            (
                "carbot/01_아침먹기/a.gif", "헬로카봇/02_세수양치/b.gif",
                "카봇/03_dress/c.gif", "hello_carbot/04_bag/d.gif",
            ),
        ),
    ],
)
def test_theme_png_and_zip_on_tablet_and_offline(
    tmp_path: Path, theme: str, theme_name: str, theme_color: str, stamp_title: str, entries: tuple[str, ...]
) -> None:
    zip_path = tmp_path / f"{theme}_morning.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in entries:
            archive.writestr(name, TINY_GIF_BYTES)
    broken_zip = tmp_path / f"{theme}_broken_image.zip"
    with zipfile.ZipFile(broken_zip, "w") as archive:
        archive.writestr(entries[0], b"invalid GIF")

    shared_png = "data:image/png;base64," + base64.b64encode(TINY_PNG_BYTES).decode()
    with dashboard_server(tmp_path / "state.json") as base_url:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context(
                viewport={"width": 1280, "height": 800}, has_touch=True, timezone_id="Asia/Seoul"
            )
            seed = {"customImages": {"step1": shared_png, "stamp": shared_png}}
            context.add_init_script(
                f"if (!localStorage.getItem('family_dashboard_state_v1')) "
                f"localStorage.setItem('family_dashboard_state_v1', JSON.stringify({json.dumps(seed)}));"
            )
            page = context.new_page()
            page.route("https://**/*", lambda route: route.abort())
            page.goto(base_url)
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            assert _read_v2_document(page)["preferences"]["customImages"]["step1"] == shared_png
            original_v1 = page.evaluate("localStorage.getItem('family_dashboard_state_v1')")
            assert _read_v2_document(page, "legacy-v1-backup")["rawState"] == original_v1
            page.reload()
            _open_parent_dialog_by_touch(page)
            dialog = page.locator("#parent-dialog")
            batch_input = page.locator("#input-batch-media")
            # ZIP paths assign the GIFs to their own theme even while another theme is active.
            batch_input.set_input_files(zip_path)
            expect(page.locator("#media-pool-status")).to_have_text("4개 저장 · 미분류 0개")
            _expect_pool_counts(page, [0] * 4)
            theme_button = dialog.locator(f'[data-theme-choice="{theme}"]')
            theme_button.click()
            expect(theme_button).to_have_attribute("aria-pressed", "true")
            expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", theme_color)
            _expect_pool_counts(page, [1] * 4)
            expect(page.locator("#header-mascot svg")).to_have_count(1)

            mascot = page.locator(f'input[data-custom-slot="mascot_{theme}"]')
            with page.expect_response(
                lambda r: r.url.endswith("/api/v2/state") and r.request.method == "POST" and r.status == 200
            ):
                mascot.set_input_files({"name": f"{theme}.png", "mimeType": "image/png", "buffer": TINY_PNG_BYTES})
            mascot_img = page.locator("#header-mascot img")
            expect(mascot_img).to_have_attribute("alt", theme_name)
            uploaded_url = mascot_img.get_attribute("src")
            assert uploaded_url.startswith("data:image/png;")
            mascot.set_input_files({"name": "broken.png", "mimeType": "image/png", "buffer": b"invalid PNG"})
            expect(page.locator("#save-status-note")).to_have_text("이미지 디코딩에 실패했습니다.")
            expect(mascot_img).to_have_attribute("src", uploaded_url)

            images = page.locator(".step-art img")
            expect(images.first).to_have_attribute("src", re.compile(r"^blob:"))
            # A rejected replacement must leave the working GIF and selection intact.
            before_bad_zip = _read_v2_document(page)
            batch_input.set_input_files(broken_zip)
            expect(page.locator("#media-pool-status")).to_contain_text("가져오기 중단")
            assert _read_v2_document(page) == before_bad_zip
            expect(images.first).to_have_attribute("src", re.compile(r"^blob:"))
            # Also exercise the PNG fallback for a damaged GIF already in an old database.
            assert page.evaluate("""async ({theme, expected}) => {
              const media = await import('./media_store.js?release=v43');
              const [saved] = (await media.loadMediaPoolByTheme())[theme].step1;
              const bytes = new Uint8Array(await saved.blob.arrayBuffer());
              if (btoa(String.fromCharCode(...bytes)) !== expected) return false;
              await media.putMediaItems([{...saved, blob: new Blob(['invalid GIF'], {type:'image/gif'})}]);
              return true;
            }""", {"theme": theme, "expected": base64.b64encode(TINY_GIF_BYTES).decode()})
            page.reload()
            _open_parent_dialog_by_touch(page)
            expect(images.first).to_have_attribute("src", shared_png)
            batch_input.set_input_files(zip_path)
            expect(images.first).to_have_attribute("src", re.compile(r"^blob:"))
            expect(page.locator("#track-mascot img")).to_have_attribute("src", uploaded_url)
            expect(page.locator(".step-card.is-active .mini-mascot img")).to_have_attribute("src", uploaded_url)
            dialog.locator('[data-theme-choice="pororo"]').click()
            expect(images.first).to_have_attribute("src", shared_png)
            _expect_pool_counts(page, [0] * 4)
            theme_button.click()
            page.locator("#btn-save-close").click()
            expect(dialog).to_be_hidden()

            for width, height in ((1280, 800), (800, 1280)):
                page.set_viewport_size({"width": width, "height": height})
                for target in (page.locator("#parent-lock-btn"), page.locator(".stamp-cta-btn")):
                    expect(target).to_be_in_viewport(ratio=0.999)
                page.locator("#clock-expand").press("Enter")
                clock = page.locator("#clock-dialog")
                expect(clock).to_be_visible()
                page.wait_for_function("document.fullscreenElement === document.documentElement")
                expect(clock.locator("#header-mascot img")).to_have_attribute("src", uploaded_url)
                expect(clock.locator(".clock-number")).to_have_count(12)
                expect(page.locator("#clock-close")).to_be_in_viewport(ratio=0.999)
                page.locator("#clock-close").tap()
                expect(clock).to_be_hidden()
                page.wait_for_function("document.fullscreenElement === null")

            page.locator(".stamp-cta-btn").tap()
            expect(page.locator(".step-card.is-done .stamp-generated img")).to_have_attribute("src", uploaded_url)
            expect(page.locator(".step-card.is-done .stamp-generated-banner")).to_have_text(stamp_title)
            context.set_offline(True)
            response = page.reload()
            assert response.from_service_worker
            expect(page.locator("html")).to_have_attribute("data-theme", theme)
            expect(mascot_img).to_have_attribute("src", uploaded_url)
            expect(page.locator(".step-card.is-done .stamp-generated img")).to_have_attribute("src", uploaded_url)
            expect(images).to_have_count(4)
            page.wait_for_function(
                """() => {
                    const images = [...document.querySelectorAll(".step-art img")];
                    return images.length === 4 && images.every(image => image.naturalWidth > 0 &&
                        image.src.startsWith(image.closest(".is-active") ? "blob:" : "data:image/png;"));
                }"""
            )
            done_card = page.locator(".step-card.is-done")
            box = done_card.locator(".undo-hold-btn").bounding_box()
            assert box is not None
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.down()
            expect(done_card).to_have_count(0, timeout=3000)
            page.mouse.up()
            expect(done_card).to_have_count(0)
            page.emulate_media(reduced_motion="reduce")
            # FEAT-004 §7.3 keeps the selected theme artwork as a still frame.
            # Compare decoded pixels with the uploaded GIF, not a generic PNG/SVG fallback.
            reference = "data:image/gif;base64," + base64.b64encode(TINY_GIF_BYTES).decode()
            pixels = """async image => {
                await image.decode();
                const canvas = document.createElement('canvas');
                canvas.width = image.naturalWidth;
                canvas.height = image.naturalHeight;
                const context = canvas.getContext('2d');
                context.drawImage(image, 0, 0);
                return {width: canvas.width, height: canvas.height,
                    pixels: [...context.getImageData(0, 0, canvas.width, canvas.height).data]};
            }"""
            expected_frame = page.evaluate(
                f"async uri => {{ const image = new Image(); image.src = uri; return ({pixels})(image); }}",
                reference,
            )
            expect(images).to_have_count(4)
            for image in images.all():
                expect(image).to_have_attribute("src", re.compile(r"^data:image/png;"))
                assert image.evaluate(pixels) == expected_frame
            expect(page.locator(".step-art svg")).to_have_count(0)
            assert page.evaluate("localStorage.getItem('family_dashboard_state_v1')") == original_v1
            context.close()
            browser.close()


@pytest.mark.parametrize("timezone_id", ["Asia/Seoul", "UTC"])
def test_morning_kst_midnight_preserves_open_run_and_starts_new_document(tmp_path: Path, timezone_id: str) -> None:
    before = datetime(2026, 12, 2, 14, 59, 58, tzinfo=timezone.utc)
    after = datetime(2026, 12, 2, 15, 0, 2, tzinfo=timezone.utc)
    with dashboard_server(tmp_path / "state.json") as url:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(timezone_id=timezone_id, has_touch=True, service_workers="block")
            context.route("https://**/*", lambda route: route.abort())
            page = context.new_page()
            page.clock.install(time=before - timedelta(seconds=1))
            page.clock.pause_at(before)
            page.goto(url, wait_until="domcontentloaded")
            expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
            page.locator(".stamp-cta-btn").tap()
            expect(page.locator(".step-card.is-done")).to_have_count(1)
            assert _read_v2_document(page)["days"]["2026-12-02"]["morning"]["doneOrder"] == ["step1"]

            page.clock.set_fixed_time(after)
            page.clock.run_for(1100)
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(page.locator(".step-card.is-done")).to_have_count(1)
            page.locator(".stamp-cta-btn").tap()
            expect(page.locator(".step-card.is-done")).to_have_count(2)
            old_run = _read_v2_document(page)["days"]["2026-12-02"]["morning"]
            assert old_run["doneOrder"] == ["step1", "step2"]
            page.close()

            page = context.new_page()
            page.clock.install(time=after)
            page.goto(url, wait_until="domcontentloaded")
            expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
            expect(page.locator(".step-card.is-done")).to_have_count(0)
            expect(page.locator(".step-card").first).to_have_attribute("aria-current", "step")
            document = _read_v2_document(page)
            assert document["days"]["2026-12-02"]["morning"] == old_run
            new_run = document["days"]["2026-12-03"]["morning"]
            assert new_run["steps"] == dict.fromkeys(("step1", "step2", "step3", "step4"), "pending")
            assert new_run["doneOrder"] == [] and new_run["finaleClaimed"] is False
            context.close()
            browser.close()


def test_stamp_feedback_timing_preferences_and_offline(tmp_path: Path) -> None:
    with dashboard_server(tmp_path / "state.json") as url:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800}, is_mobile=True, has_touch=True,
                timezone_id="Asia/Seoul", reduced_motion="no-preference",
            )
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url) else route.abort())
            context.add_init_script("""
                window.audioStarts = [];
                window.audioStops = [];
                window.speechCount = 0;
                speechSynthesis.speak = () => { speechCount += 1; };
                const originalStart = AudioBufferSourceNode.prototype.start;
                const originalStop = AudioBufferSourceNode.prototype.stop;
                AudioBufferSourceNode.prototype.start = function (when, offset, duration) {
                    originalStart.apply(this, arguments);
                    audioStarts.push({
                        ms: Math.round(this.buffer.duration * 1000),
                        when, offset, duration,
                        running: this.context.state === "running",
                    });
                };
                AudioBufferSourceNode.prototype.stop = function () {
                    originalStop.call(this);
                    audioStops.push(Math.round(this.buffer.duration * 1000));
                };
            """)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=5000)

            def progress(count: int) -> None:
                expect(page.locator("#progress-count-pill")).to_have_text(f"진행률 {count} / 4 완료")

            def audio(expected: list[int]) -> None:
                page.wait_for_function("count => audioStarts.length >= count", arg=len(expected), timeout=5000)
                assert page.evaluate("audioStarts.map(cue => cue.ms)") == expected
                assert page.evaluate("audioStarts.every(cue => cue.running)")

            page.evaluate("""
                () => {
                    document.querySelector(".stamp-cta-btn").click();
                    const next = document.querySelector(".stamp-cta-btn");
                    next.dispatchEvent(new PointerEvent("pointerdown", {
                        pointerType: "touch", pointerId: 5, isPrimary: true, bubbles: true,
                    }));
                    next.dispatchEvent(new PointerEvent("click", {
                        pointerType: "touch", pointerId: 5, isPrimary: true, bubbles: true,
                    }));
                }
            """)

            # The first real tap is tested after a cold offline restart below.
            progress(1)
            expect(page.locator(".step-card").nth(1)).to_have_attribute("aria-current", "step")
            expect(page.locator(".next-step-cue .step-art")).to_have_css("animation-name", "action-entrance")
            expect(page.locator("#track-mascot > .swim-forward")).to_have_css("animation-name", "swim-forward")
            expect(page.locator(".final-celebration")).to_have_count(0)
            expect(page.locator(".just-stamped .stamp-overlay")).to_have_css("animation-name", "stamp-land")
            assert page.locator(".just-stamped .stamp-badge-inner").evaluate(
                """element => getComputedStyle(element, "::after").animationName"""
            ) == "stamp-sparkle"
            assert page.locator(".just-stamped .stamp-badge-inner").evaluate(
                """element => getComputedStyle(element, "::before").animationName"""
            ) == "stamp-ring"
            assert page.locator(".just-stamped .stamp-overlay").evaluate("""element => {
                const landing = element.getAnimations().find(animation => animation.animationName === "stamp-land");
                return landing.effect.getKeyframes().map(frame => Math.abs(new DOMMatrix(frame.transform).a))
                    .some(scale => scale > 1.5);
            }""")
            expect(page.locator(".step-card").first.locator(".step-num-badge")).to_have_text("✓")

            page.close()
            context.set_offline(True)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=5000)
            progress(1)
            assert page.evaluate("""async () => {
                const faces = await document.fonts.load('700 20px "Pretendard Offline"', '세수·양치');
                return faces.length === 1 && faces[0].status === "loaded";
            }""")
            page.locator(".stamp-cta-btn").tap()
            progress(2)
            audio([315])
            assert page.evaluate("speechCount") == 0

            page.wait_for_timeout(330)
            page.locator(".stamp-cta-btn").tap()
            progress(3)
            audio([315, 315])
            page.wait_for_timeout(330)
            page.evaluate("""() => {
                window.waveStarts = [];
                window.waveOverlap = false;
                window.waveSamplingDone = false;
                document.addEventListener("animationstart", event => {
                    if (event.animationName !== "stamp-wave") return;
                    const cards = [...document.querySelectorAll(".step-card")];
                    waveStarts.push(cards.indexOf(event.target.closest(".step-card")) + 1);
                    if (waveStarts.length !== 1) return;
                    const start = performance.now();
                    function sample(now) {
                        const airborne = cards.filter(card => {
                            const transform = getComputedStyle(card.querySelector(".stamp-badge-inner")).transform;
                            return transform !== "none" && new DOMMatrixReadOnly(transform).m42 < -8;
                        });
                        if (airborne.length > 1) waveOverlap = true;
                        if (now - start < 1035) requestAnimationFrame(sample);
                        else waveSamplingDone = true;
                    }
                    requestAnimationFrame(sample);
                });
            }""")
            page.locator(".stamp-cta-btn").tap()
            progress(4)
            audio([315, 315, 315, 2440])
            assert page.evaluate("audioStarts[3].when === audioStarts[2].when")
            waves = page.locator(".final-celebration .stamp-badge-inner")
            expect(waves).to_have_count(4)
            assert waves.evaluate_all("""badges => badges.map(badge => {
                const style = getComputedStyle(badge);
                return [style.animationName, style.animationDelay];
            })""") == [
                ["stamp-wave, stamp-finale", "0.6s, 1.7s"],
                ["stamp-wave, stamp-finale", "0.865s, 1.7s"],
                ["stamp-wave, stamp-finale", "1.13s, 1.7s"],
                ["stamp-wave, stamp-finale", "1.395s, 1.7s"],
            ]
            expect(page.locator("#cheer-bubble")).to_have_css("animation-name", "cheer-pop")
            page.wait_for_function("waveStarts.length === 4 && waveSamplingDone")
            assert page.evaluate("waveStarts") == [1, 2, 3, 4]
            assert not page.evaluate("waveOverlap")
            expect(page.locator("#track-mascot > .swim-forward")).to_have_count(0)
            expect(page.locator("#cheer-bubble")).to_contain_text("준비 끝! 이제 출발해요!")

            undo = page.locator(".undo-hold-btn")
            box = undo.bounding_box()
            assert box is not None
            x = box["x"] + box["width"] / 2
            y = box["y"] + box["height"] / 2
            page.touchscreen.tap(x, y)
            progress(4)
            audio([315, 315, 315, 2440])

            undo.evaluate("""
                (button, point) => {
                    const event = (type, pointerId) => new PointerEvent(type, {
                        pointerId, pointerType: "touch", button: 0, bubbles: true,
                        cancelable: true, clientX: point.x, clientY: point.y,
                    });
                    button.dispatchEvent(event("pointerdown", 5));
                    button.dispatchEvent(event("pointerdown", 6));
                    button.dispatchEvent(event("pointerup", 6));
                }
            """, {"x": x, "y": y})
            progress(3)
            audio([315, 315, 315, 2440, 90])
            expect(page.locator(".just-unstamped")).to_have_count(1)
            page.wait_for_timeout(410)
            page.locator(".stamp-cta-btn").tap()
            progress(4)
            audio([315, 315, 315, 2440, 90, 315, 2440])
            assert page.evaluate("audioStarts.at(-1).offset + audioStarts.at(-1).duration") == pytest.approx(1.67)
            expect(page.locator(".stamp-sequence")).to_have_count(4)
            page.wait_for_function("waveStarts.length === 8")
            assert page.evaluate("waveStarts.slice(4)") == [1, 2, 3, 4]
            expect(page.locator(".final-celebration")).to_have_count(0)

            page.reload(wait_until="domcontentloaded")
            progress(4)
            expect(page.locator(".final-celebration")).to_have_count(0)
            expect(page.locator(".stamp-sequence")).to_have_count(0)
            assert page.evaluate("audioStarts.length") == 0
            assert _read_v2_document(page)["preferences"]["ttsEnabled"] is True

            page.emulate_media(reduced_motion="reduce")
            expect(page.locator("html")).to_have_attribute("data-reduced-motion", "")
            _open_parent_dialog_by_touch(page)
            page.locator("#chk-sound").uncheck()
            page.locator("#chk-reduce-motion").check()
            page.locator('[data-preview-sound="final"]').click()
            audio([315, 2440])
            assert page.evaluate("speechCount") == 0

            page.evaluate("""
                () => {
                    Object.defineProperty(document, "visibilityState", {value: "hidden", configurable: true});
                    document.dispatchEvent(new Event("visibilitychange"));
                    delete document.visibilityState;
                }
            """)
            assert page.evaluate("audioStops.includes(2440)")

            page.locator("#chk-final-jingle").uncheck()
            page.locator('[data-preview-sound="final"]').click()
            audio([315, 2440, 315])
            progress(4)
            page.locator("#btn-close-dialog").click()
            page.emulate_media(reduced_motion="no-preference")
            expect(page.locator("html")).to_have_attribute("data-reduced-motion", "")

            prior_day = page.evaluate("new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Seoul'}).format(new Date())")
            # Playwright numeric clock times use seconds; Date.now() uses milliseconds.
            tomorrow = datetime.fromtimestamp(page.evaluate("Date.now()") / 1000, tz=timezone.utc) + timedelta(days=1)
            page.clock.set_fixed_time(tomorrow)
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            # An open document owns its original run even after the Seoul date changes.
            progress(4)
            assert _read_v2_document(page)["days"][prior_day]["morning"]["doneOrder"] == ["step1", "step2", "step3", "step4"]
            page.close()
            page = context.new_page()
            page.clock.install(time=tomorrow)
            page.goto(url, wait_until="domcontentloaded")
            waves = page.locator(".final-celebration .stamp-badge-inner")
            progress(0)
            expect(page.locator("html")).to_have_attribute("data-reduced-motion", "")
            for completed in range(1, 5):
                page.locator(".stamp-cta-btn").tap()
                progress(completed)
                if completed < 4:
                    expect(page.locator("#track-mascot > .swim-forward")).to_have_css("animation-name", "none")
                page.wait_for_timeout(330)
            assert page.evaluate("audioStarts.length") == 0
            expect(page.locator(".step-card.is-done")).to_have_count(4)
            expect(page.locator("#cheer-bubble")).to_contain_text("이제 출발해요!")
            assert waves.evaluate_all("""badges => badges.map(badge => [
                getComputedStyle(badge).animationName, getComputedStyle(badge, "::after").animationName
            ])""") == [["none", "none"]] * 4
            expect(page.locator(".just-stamped .stamp-overlay")).to_have_css("animation-name", "none")

            _open_parent_dialog_by_touch(page)
            parent = page.locator("#parent-dialog")
            parent.get_by_role("tab", name="하원", exact=True).click()
            parent.locator("#btn-open-routine").click()
            expect(parent).to_be_hidden()
            first_word = page.locator(".play-word").first
            expect(first_word).to_be_visible()
            first_word.tap()
            page.wait_for_function("audioStarts.length === 1 && audioStarts[0].ms > 15_000")
            assert page.evaluate("audioStarts[0].duration") > .22
            assert page.evaluate("speechCount") == 0
            context.close()
            browser.close()


def test_private_image_references_never_start_requests(tmp_path):
    with dashboard_server(tmp_path / "v1.json") as origin, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(service_workers="block")
        requests = []
        page.on("request", lambda r: requests.append(r.resource_type) if "/untrusted-" in r.url else None)
        page.route("https://**/*", lambda route: route.abort())
        page.add_init_script("""localStorage.setItem('family_dashboard_state_v1', JSON.stringify({
            customImages: {mascot_babyshark:'https://example.invalid/untrusted-mascot',
              step1:'/untrusted-step',stamp:'https://example.invalid/untrusted-stamp'}
        }))""")
        page.clock.install()
        page.goto(origin)
        expect(page.locator("#cards-grid .step-card")).to_have_count(4)
        expect(page.locator('[data-step-id="step1"] .step-art svg')).to_be_visible()
        page.locator("#parent-lock-btn").focus()
        page.keyboard.down("Space")
        page.clock.fast_forward(3010)
        page.keyboard.up("Space")
        expect(page.locator("#parent-dialog .image-slot-card").first).to_be_visible()
        assert page.evaluate("""async () => {
            const version = document.querySelector('meta[name="family-dashboard-release"]').content;
            const {readState} = await import('./routine_store.js?release='+version);
            return (await readState()).preferences.customImages.step1;
        }""") == "/untrusted-step"
        assert not requests
        browser.close()


def test_morning_weather_rejects_ambiguous_hours_units_and_invalid_cache(tmp_path):
    with dashboard_server(tmp_path / "v1.json") as origin, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(service_workers="block")
        page.clock.install(time=datetime(2026, 12, 7, 0, 10, tzinfo=timezone.utc))
        page.route("https://**/*", lambda route: route.abort())
        forecast = {
            "current_units": {"temperature_2m": "°F"},
            "current": {"time": "2026-12-07T09:00", "temperature_2m": 47, "weather_code": 0},
            "daily": {"time": ["2026-12-07"] * 2, "temperature_2m_min": [1, 2]},
            "hourly": {"time": ["2026-12-07T09:00"] * 2 + ["2026-12-07T12:00", "2026-12-07T16:00"],
                       "temperature_2m": [12, 13, 0, 4], "apparent_temperature": [8, 9, 0, 0],
                       "precipitation_probability": [30, 35, 0, 0]},
        }
        page.route("https://api.open-meteo.com/**", lambda route: route.fulfill(json=forecast))
        page.route("https://air-quality-api.open-meteo.com/**", lambda route: route.fulfill(json={
            "current": {"time": "2026-12-07T09:00", "pm10": 0, "pm2_5": 5},
            "current_units": {"pm2_5": "mg/m³"},
        }))
        page.goto(origin)
        expect(page.locator("#weather-cond")).to_have_text("맑음")
        expect(page.locator("#weather-temp")).to_be_hidden()
        expect(page.locator("#air-grade")).to_have_text("확인 불가")
        expect(page.locator("#air-pm25")).to_be_hidden()
        expect(page.locator("#weather-range")).to_be_hidden()
        expect(page.locator("#hourly-strip strong")).to_have_text(["—", "0°", "—", "—"])
        expect(page.locator("#commute-09 [data-feels]")).to_have_text("미확인")
        expect(page.locator("#commute-16 [data-rain]")).to_have_text("0%")
        page.evaluate("""() => {
          const key='family_dashboard_weather_cache_v2', cache=JSON.parse(localStorage.getItem(key));
          cache.commute[16].rain=140; cache.hourly[2]=900; cache.tempC=-500;
          localStorage.setItem(key,JSON.stringify(cache));
        }""")
        page.unroute("https://api.open-meteo.com/**")
        page.reload()
        expect(page.locator("#weather-source")).to_be_visible()
        expect(page.locator("#commute-16 [data-rain]")).to_have_text("미확인")
        expect(page.locator("#hourly-strip strong")).to_have_text(["—", "0°", "—", "—"])
        expect(page.locator("#weather-temp")).to_be_hidden()
        browser.close()


def test_settings_resume_after_unreachable_mirror_on_reload(tmp_path):
    with dashboard_server(tmp_path / "v1.json") as origin, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(service_workers="block", has_touch=True)
        page.route("https://**/*", lambda route: route.abort())
        page.clock.install(time=datetime.fromisoformat("2026-12-07T08:00:00+09:00"))
        page.set_default_timeout(10000)
        copies = []
        endpoint = origin + "api/v2/state"
        page.on("request", lambda r: copies.append(r.method) if r.url == endpoint else None)
        with page.expect_response(lambda r: r.url == endpoint and r.request.method == "GET"):
            page.goto(origin)
        metadata = """async (paused) => {
          const v = document.querySelector('meta[name="family-dashboard-release"]').content;
          const store = await import('./routine_store.js?release='+v);
          return (await store.readMirrorMeta())?.paused === paused;
        }"""
        page.wait_for_function(metadata, arg=False)
        page.route(origin + "api/health", lambda route: route.abort())
        page.reload()
        page.wait_for_function(metadata, arg=True)
        page.locator(".stamp-cta-btn").tap()
        expect(page.locator('[data-step-id="step1"]')).to_have_attribute("data-step-state", "done")
        page.locator("#parent-lock-btn").focus()
        page.keyboard.down("Space")
        page.clock.fast_forward(3010)
        page.keyboard.up("Space")
        expect(page.locator("#parent-dialog")).to_be_visible()
        assert copies == ["GET"]
        page.unroute(origin + "api/health")
        retry = page.locator("#btn-retry-mirror")
        expect(retry).to_be_visible()
        with page.expect_response(lambda r: r.url == endpoint and r.request.method == "POST") as written:
            retry.tap()
        assert written.value.status == 200
        expect(retry).to_be_hidden()
        page.wait_for_function(metadata, arg=False)
        assert copies.count("POST") == 1
        assert page.request.get(endpoint).json()["state"]["days"]["2026-12-07"]["morning"]["doneOrder"] == ["step1"]
        browser.close()
