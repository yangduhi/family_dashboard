"""Child and parent interaction on the production dashboard with synthetic weather only."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import threading

import pytest
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
AFTER = ["shoes_away", "outerwear_away", "bag_away", "wash_hands"]
WEATHER = {
    "timezone": "Asia/Seoul",
    "current": {"time": "2026-12-04T17:00", "temperature_2m": 5, "weather_code": 0},
    "daily": {"time": ["2026-12-04", "2026-12-05"], "temperature_2m_min": [1, -2],
              "temperature_2m_max": [5, 9], "weather_code": [0, 3]},
    "hourly": {"time": [f"2026-12-{day}T{hour:02d}:00" for day in ("04", "05") for hour in (9, 12, 15, 18)],
               "temperature_2m": [5, 4, 3, 2, 0, 4, 9, 3]},
}


@pytest.fixture(scope="module")
def browser_and_url():
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT / "web")))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                yield browser, f"http://127.0.0.1:{server.server_port}/"
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def open_settings(page):
    lock = page.locator("#parent-lock-btn")
    lock.focus()
    page.keyboard.down("Space")
    page.clock.fast_forward(3010)
    page.keyboard.up("Space")
    expect(page.locator("#parent-dialog")).to_be_visible()


def screenshot(page, label):
    directory = os.getenv("FAMILY_DASHBOARD_VISUAL_DIR")
    if directory:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path / f"{label}.png"), animations="disabled")


def open_weather_page(browser_and_url, size):
    browser, url = browser_and_url
    context = browser.new_context(viewport={"width": size[0], "height": size[1]}, timezone_id="Asia/Seoul",
                                  reduced_motion="reduce", service_workers="block")
    page = context.new_page()
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**/*", lambda route: route.abort())
    page.route("https://api.open-meteo.com/**", lambda route: route.fulfill(json=WEATHER))
    page.route("https://air-quality-api.open-meteo.com/**", lambda route: route.fulfill(json={}))
    page.route("**/api/health", lambda route: route.fulfill(status=404))
    page.clock.install(time=datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc))
    return context, page, url, errors


@pytest.mark.parametrize("theme", ["babyshark", "pororo", "tayo", "numberblocks"])
@pytest.mark.parametrize("size", [(1280, 800), (800, 1280)], ids=["landscape", "portrait"])
def test_child_parent_design_and_restored_order(browser_and_url, theme, size):
    context, page, url, errors = open_weather_page(browser_and_url, size)
    prefix = f"{theme}-{size[0]}x{size[1]}"
    shell = page.locator("#dashboard-shell")
    cards = page.locator("#cards-grid .step-card")
    parent = page.locator("#parent-dialog")
    try:
        page.goto(url)
        expect(shell).to_have_attribute("data-routine-id", "morning")
        open_settings(page)
        parent.get_by_role("tab", name="하원", exact=True).focus()
        page.keyboard.press("End")
        parent.get_by_role("tab", name="하원", exact=True).click()
        expect(parent.get_by_role("tabpanel")).to_have_count(1)
        parent.locator(f'[data-theme-choice="{theme}"]').click()
        expect(parent.locator(f'[data-theme-choice="{theme}"]')).to_have_attribute("aria-pressed", "true")
        expect(shell).to_have_attribute("data-routine-id", "morning")
        screenshot(page, prefix + "-settings")
        parent.locator("#btn-open-routine").click()
        expect(parent).to_be_hidden()
        expect(shell).to_have_attribute("data-routine-id", "after_school")
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
        expect(page.locator(".progress-band")).to_be_hidden()
        expect(page.locator("#after-school-weather")).to_be_visible()
        expect(page.locator("[data-forecast-date]")).to_have_attribute("datetime", "2026-12-05")
        expect(page.locator('[data-forecast-hour="9"]')).to_have_text("0°C")
        assert cards.evaluate_all("(items) => items.map(item => item.dataset.stepId)") == AFTER
        boxes = [card.bounding_box() for card in cards.all()]
        assert all(box and box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size[0] + 1
                   and box["y"] + box["height"] <= size[1] + 1 for box in boxes)
        assert len({round(box["x"], -1) for box in boxes}) == (4 if size[0] > size[1] else 2)
        header = page.locator(".header-band").bounding_box()
        assert 0 <= boxes[0]["y"] - (header["y"] + header["height"]) <= 55
        clock = page.locator("#clock-home").bounding_box()
        weather = page.locator(".weather-zone").bounding_box()
        assert clock and weather
        if size[0] <= 840:
            assert weather["y"] >= clock["y"] + clock["height"] - 1
        else:
            assert weather["x"] >= clock["x"] + clock["width"] - 1
        screenshot(page, prefix + "-initial")

        def stamp(step):
            current = page.locator(f'[data-step-id="{step}"]')
            expect(current).to_have_attribute("aria-current", "step")
            page.clock.fast_forward(350)
            current.get_by_role("button").click()
            expect(current).to_have_attribute("data-step-state", "done")

        def coat():
            open_settings(page)
            parent.locator("#btn-coat-skip").click()
            parent.locator("#btn-close-dialog").click()
            expect(parent).to_be_hidden()

        stamp("shoes_away")
        coat()
        expect(page.locator('[data-step-id="outerwear_away"]')).to_have_attribute("data-step-state", "skipped")
        expect(cards.locator(".active-speech")).to_have_text(["✓ 완료", "— 생략", "지금", "대기"])
        screenshot(page, prefix + "-skipped")
        stamp("bag_away")
        stamp("wash_hands")
        expect(page.locator("#after-school-status")).to_contain_text("3개 완료 · 1개 생략")
        expect(page.locator("#cards-grid [aria-current]")).to_have_count(0)
        screenshot(page, prefix + "-complete")
        coat()
        expect(page.locator('#cards-grid [aria-current="step"]')).to_have_attribute("data-step-id", "outerwear_away")
        screenshot(page, prefix + "-restored")
        stamp("outerwear_away")
        undo = page.locator('[data-step-id="outerwear_away"] .undo-hold-btn')
        undo.focus()
        page.keyboard.down("Space")
        page.clock.fast_forward(1510)
        page.keyboard.up("Space")
        expect(page.locator("#after-school-status")).to_contain_text("3개 완료 · 0개 생략")
        expect(page.locator('#cards-grid [aria-current="step"]')).to_have_attribute("data-step-id", "outerwear_away")
        page.reload()
        expect(shell).to_have_attribute("data-routine-id", "after_school")
        expect(page.locator('#cards-grid [aria-current="step"]')).to_have_attribute("data-step-id", "outerwear_away")
        open_settings(page)
        parent.get_by_role("tab", name="등원", exact=True).click()
        expect(parent.get_by_role("tabpanel")).to_have_count(1)
        parent.locator("#btn-open-routine").click()
        expect(parent).to_be_hidden()
        expect(page.locator(".progress-band")).to_be_visible()
        expect(page.locator("#after-school-weather")).to_be_hidden()
        expect(page.locator('#cards-grid [aria-current="step"]')).to_have_attribute("data-step-id", "step1")
        assert not errors, errors
    finally:
        context.close()


def weather_geometry(page, root):
    """Measure the visible native layout, including the after-school slot's children."""
    row = root.locator(":scope > .weather-main-row")
    footer = root.locator(":scope > .weather-footer")
    expect(row).to_have_count(1)
    expect(row).to_be_visible()
    expect(row).to_have_css("display", "grid")
    expect(footer).to_have_count(1)
    expect(footer).to_be_visible()
    expect(footer).to_have_css("border-top-width", "1px")
    boxes = {"zone": page.locator(".weather-zone").bounding_box(),
             "header": page.locator(".header-band").bounding_box(),
             "clock": page.locator("#clock-home").bounding_box(),
             "row": row.bounding_box(), "footer": footer.bounding_box()}
    for column in ("weather-now", "weather-hourly", "weather-tomorrow"):
        locator = row.locator(f":scope > .{column}")
        expect(locator).to_have_count(1)
        expect(locator).to_be_visible()
        boxes[column] = locator.bounding_box()
    for name, box in boxes.items():
        assert box and box["width"] > 0 and box["height"] > 0, (name, box)
        assert 0 <= box["x"] < box["x"] + box["width"] <= page.viewport_size["width"] + 1, (name, box)
    assert boxes["footer"]["y"] >= boxes["row"]["y"] + boxes["row"]["height"] - 1
    return boxes, footer.evaluate("""el => {
      const s=getComputedStyle(el);
      return [s.borderTopWidth,s.borderTopStyle,s.borderTopColor,s.paddingTop];
    }""")


@pytest.mark.parametrize("size", [(1280, 800), (800, 1280), (841, 1280), (840, 1280),
                                 (571, 1280), (570, 1280)], ids=lambda size: f"{size[0]}x{size[1]}")
def test_production_weather_layout_parity_tomorrow_only_and_restore(browser_and_url, size):
    context, page, url, errors = open_weather_page(browser_and_url, size)
    zone = page.locator(".weather-zone")
    slot = zone.locator("#after-school-weather")
    native = zone.locator(":scope > .weather-main-row, :scope > .weather-footer")
    try:
        page.goto(url)
        expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
        expect(page.locator("#weather-temp")).to_have_text("5°")
        expect(page.locator("#weather-temp")).to_be_visible()
        expect(page.locator("#hourly-strip strong")).to_have_text(["5°", "4°", "3°", "2°"])
        expect(native).to_have_count(2)
        for element in native.all():
            expect(element).to_be_visible()
        await_fonts = "async () => {await document.fonts.load('400 16px \"Pretendard Offline\"');await document.fonts.ready;}"
        page.evaluate(await_fonts)
        morning, morning_line = weather_geometry(page, zone)
        original_label = zone.get_attribute("aria-label")
        morning_text = [element.inner_text() for element in native.all()]

        def switch_routine(label, routine_id):
            open_settings(page)
            parent = page.locator("#parent-dialog")
            parent.get_by_role("tab", name=label, exact=True).click()
            parent.locator("#btn-open-routine").click()
            expect(parent).to_be_hidden()
            expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", routine_id)

        def assert_geometry(boxes, line):
            assert line == morning_line
            # Positive dimensions above prevent hidden or absent columns passing parity.
            for name in boxes:
                for key in ("x", "y", "width", "height"):
                    assert boxes[name][key] == pytest.approx(morning[name][key], abs=1), (name, key, boxes)
            clock, card, header = boxes["clock"], boxes["zone"], boxes["header"]
            assert clock["x"] >= header["x"]
            assert clock["y"] >= header["y"]
            if size[0] <= 840:
                assert card["y"] >= clock["y"] + clock["height"] - 1
            else:
                assert clock["y"] + clock["height"] / 2 == pytest.approx(
                    header["y"] + header["height"] / 2, abs=1)
                assert card["x"] >= clock["x"] + clock["width"] - 1
            now, hourly, tomorrow = (boxes[name] for name in ("weather-now", "weather-hourly", "weather-tomorrow"))
            if size[0] <= 570:
                assert now["x"] + now["width"] <= tomorrow["x"] + 1
                assert hourly["y"] >= max(now["y"] + now["height"], tomorrow["y"] + tomorrow["height"]) - 1
                assert hourly["width"] == pytest.approx(boxes["row"]["width"], abs=1)
            else:
                assert now["x"] + now["width"] <= hourly["x"] + 1
                assert hourly["x"] + hourly["width"] <= tomorrow["x"] + 1

        def assert_accessible_mode(after):
            for name in ("시간별 기온", "내일", "등원", "하원"):
                expect(zone.get_by_role("region", name=name, exact=True)).to_have_count(0 if after else 1)
            for name in ("내일 시간별 기온", "하루 기온"):
                expect(zone.get_by_role("region", name=name, exact=True)).to_have_count(1 if after else 0)
            expect(page.get_by_role("region", name="서울 내일 날씨", exact=True)).to_have_count(1 if after else 0)

        assert_geometry(morning, morning_line)
        assert_accessible_mode(False)
        switch_routine("하원", "after_school")
        expect(zone).to_have_attribute("aria-label", "서울 내일 날씨")
        expect(slot).to_be_visible()
        expect(slot.locator("[data-forecast-date]")).to_have_attribute("datetime", "2026-12-05")
        expect(slot.locator("[data-forecast-date]")).to_have_text("내일 (12월 5일 토요일)")
        expect(slot.locator(".weather-now [data-forecast-condition]")).to_have_text("흐림")
        expect(slot.locator(".weather-hourly [data-forecast-hour]")).to_have_text(["0°C", "4°C", "9°C", "3°C"])
        assert slot.locator("[data-forecast-hour]").evaluate_all("items => items.map(el => el.dataset.forecastHour)") == ["9", "12", "15", "18"]
        forecast_range = slot.locator(".weather-tomorrow dl[data-forecast-range]")
        expect(forecast_range).to_be_visible()
        expect(forecast_range.locator("dt")).to_have_text(["최저", "최고"])
        expect(forecast_range.locator("dd[data-forecast-low]")).to_have_text("-2°C")
        expect(forecast_range.locator("dd[data-forecast-high]")).to_have_text("9°C")
        source = slot.locator("[data-forecast-source]")
        expect(source).to_be_visible()
        assert source.evaluate("el => Boolean(el.closest('.weather-footer'))")
        expect(source).to_contain_text("서울 · Open-Meteo")
        expect(source).to_contain_text("KST")
        for element in native.all():
            expect(element).to_be_hidden()
        for selector in ("#weather-temp", "#weather-cond", "#weather-range", "#date-pill",
                         "#hourly-strip", "#commute-09", "#commute-16", ".air-badge"):
            expect(zone.locator(selector)).to_have_count(1)
            expect(zone.locator(selector)).to_be_hidden()
        after, after_line = weather_geometry(page, slot)
        assert_geometry(after, after_line)
        assert_accessible_mode(True)

        page.reload()
        expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "after_school")
        expect(slot.locator("[data-forecast-hour='9']")).to_have_text("0°C")
        page.evaluate(await_fonts)
        restored_after, restored_line = weather_geometry(page, slot)
        assert_geometry(restored_after, restored_line)
        assert_accessible_mode(True)
        switch_routine("등원", "morning")
        expect(slot).to_be_hidden()
        expect(zone).to_have_attribute("aria-label", original_label)
        for element in native.all():
            expect(element).to_be_visible()
        assert [element.inner_text() for element in native.all()] == morning_text
        restored, restored_line = weather_geometry(page, zone)
        assert_geometry(restored, restored_line)
        assert_accessible_mode(False)
        assert not errors, errors
    finally:
        context.close()


def test_touch_storage_failure_and_hold_boundaries(browser_and_url):
    browser, url = browser_and_url
    context = browser.new_context(has_touch=True, service_workers="block", timezone_id="Asia/Seoul")
    context.route("https://**/*", lambda route: route.abort())
    context.route("**/api/health", lambda route: route.fulfill(status=404))
    # LAN HTTP can provide IndexedDB and getRandomValues without randomUUID.
    context.add_init_script("Object.defineProperty(crypto, 'randomUUID', {value: undefined})")
    page = context.new_page()
    page.clock.install(time=datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc))
    page.clock.pause_at(datetime(2026, 12, 4, 8, 0, 1, tzinfo=timezone.utc))
    try:
        page.goto(url)
        first = page.locator('[data-step-id="step1"]')
        expect(first).to_have_attribute("aria-current", "step")
        page.evaluate("""() => {
          const original = IDBObjectStore.prototype.put;
          IDBObjectStore.prototype.put = function(value, key) {
            if (this.name === 'documents' && key === 'state') {
              IDBObjectStore.prototype.put = original;
              this.transaction.abort();
              throw new DOMException('synthetic write failure', 'QuotaExceededError');
            }
            return original.call(this, value, key);
          };
        }""")
        first.locator(".stamp-cta-btn").tap()
        expect(first.get_by_role("alert")).to_have_text("저장하지 못했어요. 한 번 더 눌러 주세요.")
        expect(first).to_have_attribute("data-step-state", "pending")
        expect(page.locator(".just-stamped, .final-celebration")).to_have_count(0)
        first.locator(".stamp-cta-btn").tap()
        expect(first).to_have_attribute("data-step-state", "done")
        undo = first.locator(".undo-hold-btn")
        undo.focus()
        page.keyboard.down("Space")
        page.clock.run_for(1499)
        expect(first).to_have_attribute("data-step-state", "done")
        page.keyboard.up("Space")
        page.clock.run_for(50)
        expect(first).to_have_attribute("data-step-state", "done")
        page.keyboard.down("Space")
        page.clock.run_for(1500)
        page.keyboard.up("Space")
        expect(first).to_have_attribute("data-step-state", "pending")
        expect(page.locator(".is-done")).to_have_count(0)
        page.clock.set_fixed_time(datetime(2026, 12, 5, 0, tzinfo=timezone.utc))
        page.clock.run_for(1001)
        open_settings(page)
        dialog = page.locator("#parent-dialog")
        dialog.get_by_role("tab", name="하원", exact=True).click()
        dialog.locator("#btn-coat-skip").click()
        expect(dialog.locator("#btn-coat-skip")).to_have_text("겉옷 다시 하기")
        expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
        dialog.locator("#btn-open-routine").click()
        expect(page.locator('[data-step-id="outerwear_away"]')).to_have_attribute("data-step-state", "skipped")
    finally:
        context.close()
