from datetime import date, datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import shutil
import threading
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from app.server import DashboardHTTPServer, start_server

ROOT = Path(__file__).resolve().parents[1]


def assert_clock_numeral_positions(clock):
    numbers = clock.locator(".clock-number")
    assert numbers.all_text_contents() == [str(hour) for hour in range(1, 13)]
    face = clock.bounding_box()
    boxes = []
    for hour, number in enumerate(numbers.all(), start=1):
        expect(number).to_be_visible()
        expect(number).to_have_css("rotate", "none")
        expect(number).to_have_css("transform", "none")
        box = number.bounding_box()
        left, top = box["x"], box["y"]
        right, bottom = left + box["width"], top + box["height"]
        assert face["x"] <= left < right <= face["x"] + face["width"], hour
        assert face["y"] <= top < bottom <= face["y"] + face["height"], hour
        x = (left + box["width"] / 2 - face["x"]) / face["width"] - 0.5
        y = (top + box["height"] / 2 - face["y"]) / face["height"] - 0.5
        angle = math.radians(30 * hour)
        assert abs(x - 0.42 * math.sin(angle)) < 0.02, hour
        assert abs(y + 0.42 * math.cos(angle)) < 0.02, hour
        for other_left, other_top, other_right, other_bottom in boxes:
            assert right < other_left or other_right < left or bottom < other_top or other_bottom < top, hour
        boxes.append((left, top, right, bottom))


def assert_calendar_fit(page, calendar, last_date, screenshot_dir, label):
    original_viewport = page.viewport_size
    for width, height in [(1280, 800), (1024, 640), (800, 1280), (390, 844), (320, 568), (640, 360), (568, 320)]:
        page.set_viewport_size({"width": width, "height": height})
        panel = calendar.locator(".calendar-month")
        expect(panel).to_have_count(1)
        audit = calendar.evaluate("""dialog => {
            const month = dialog.querySelector('.calendar-month');
            const days = [...month.querySelectorAll('.calendar-days > li')];
            const {left, top, right, bottom} = days.at(-1).getBoundingClientRect();
            const measured = [dialog, dialog.querySelector(':scope > .dialog-body'), month,
              ...dialog.querySelectorAll('.calendar-days, .calendar-days > li, .calendar-days button')];
            return {overflowX: Math.max(...measured.map(el => el.scrollWidth - el.clientWidth)),
                    overflowY: Math.max(...measured.map(el => el.scrollHeight - el.clientHeight)),
                    overflowNodes: measured.filter(el => el.scrollHeight - el.clientHeight > 1 ||
                      el.scrollWidth - el.clientWidth > 1).map(el => ({
                        node: el.id || el.className || el.tagName, date: el.dataset.date,
                        client: [el.clientWidth, el.clientHeight], scroll: [el.scrollWidth, el.scrollHeight]})),
                    overlaps: [...dialog.querySelectorAll('.calendar-count')].some(count =>
                      count.previousElementSibling.getBoundingClientRect().right > count.getBoundingClientRect().left + 1),
                    wrappedCount: [...dialog.querySelectorAll('.calendar-count')].some(count =>
                      count.clientHeight > parseFloat(getComputedStyle(count).lineHeight) + 1),
                    last: {left, top, right, bottom, date: days.at(-1).querySelector('time').dateTime,
                      rows: new Set(days.map(el => el.offsetTop)).size,
                      columns: new Set(days.map(el => el.offsetLeft)).size}};
        }""")
        assert audit["overflowX"] <= 1 and audit["overflowY"] <= 1, (width, height, audit)
        assert not audit["overlaps"], (width, height, audit)
        assert not audit["wrappedCount"], (width, height, audit)
        actual = audit["last"]
        assert actual["date"] == last_date and actual["columns"] == 7
        assert 0 <= actual["left"] < actual["right"] <= width
        assert 0 <= actual["top"] < actual["bottom"] <= height
        last = date.fromisoformat(last_date)
        leading = (last.replace(day=1).weekday() + 1) % 7
        assert actual["rows"] == math.ceil((leading + last.day) / 7)
        preview = panel.locator(".calendar-preview").first
        expect(preview).to_be_visible()
        assert preview.evaluate("el => el.clientWidth > 0 && el.clientHeight >= parseFloat(getComputedStyle(el).lineHeight) - 1")
        if screenshot_dir:
            path = Path(screenshot_dir) / f"calendar-{label}-{width}x{height}"
            page.screenshot(path=path.with_suffix(".png"))
            path.with_suffix(".json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    page.set_viewport_size(original_viewport)


def assert_calendar_weekend_styles(calendar):
    gray = "rgb(240, 241, 242)"
    for panel in calendar.locator(".calendar-month").all():
        headers = panel.locator(".calendar-weekdays span")
        expect(headers).to_have_text(list("일월화수목금토"))
        styles = headers.evaluate_all("els => els.map(el => getComputedStyle(el).backgroundColor)")
        assert [i for i, color in enumerate(styles) if color == gray] == [0, 6]
        cells = panel.locator(".calendar-days > li").evaluate_all("""els => els.map(el => ({
            date: el.querySelector('time').dateTime, color: getComputedStyle(el).backgroundColor,
            height: el.getBoundingClientRect().height}))""")
        assert max(cell["height"] for cell in cells) - min(cell["height"] for cell in cells) <= 1
        for cell in cells:
            assert (cell["color"] == gray) == (date.fromisoformat(cell["date"]).weekday() >= 5)


def test_calendar_six_week_month_fits_in_one_screen(tmp_path):
    server = start_server(ROOT / "web", store={"items": []}, state_file=tmp_path / "state.json", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    html = (ROOT / "web/index.html").read_text(encoding="utf-8").replace('<html ', '<html data-supplies-enabled="true" ', 1)
    fixture = json.loads((ROOT / "tests/fixtures/supplies-today.json").read_text(encoding="utf-8"))
    january = {"month": "2027-01", "status": "AVAILABLE", "events": [
        {"date": "2027-01-31", "title": f"겨울 행사 {i + 1}", "audience": "SHARED"} for i in range(14)]}
    screenshot_dir = os.environ.get("FAMILY_SUPPLIES_SCREENSHOT_DIR")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            payload = {**fixture, "targetDate": "2027-01-01", "serverNow": "2026-12-31T15:01:00Z",
                       "checkedAt": "2026-12-31T15:00:00Z", "publishedAt": "2026-12-31T15:00:30Z",
                       "evaluatedAt": "2026-12-31T15:01:00Z",
                       "state": "EMPTY", "items": [], "monthlyCalendar": january,
                       "nextMonthlyCalendar": {"month": "2027-02", "status": "AVAILABLE", "events": [
                           {"date": "2027-02-01", "title": "다음 달 행사", "audience": "SHARED"}]}}
            context = browser.new_context(service_workers="block", timezone_id="America/Los_Angeles")
            context.route("https://**/*", lambda route: route.abort())
            context.route(origin, lambda route: route.fulfill(content_type="text/html", body=html))
            context.route(origin + "api/supplies/today", lambda route: route.fulfill(json=payload))
            page = context.new_page()
            page.clock.install(time=datetime.fromisoformat(payload["serverNow"]))
            page.goto(origin)
            page.locator("#supplies-button").click()
            page.locator("#calendar-button").click()
            calendar = page.locator("#calendar-dialog")
            assert page.evaluate("new Date().getMonth()") == 11
            expect(calendar.get_by_role("region", name="2027년 1월", exact=True)).to_be_visible()
            expect(calendar).not_to_contain_text("다음 달 행사")
            assert_calendar_fit(page, calendar, "2027-01-31", screenshot_dir, "january")
            trigger = calendar.locator('button[data-date="2027-01-31"]')
            trigger.press("Enter")
            detail = page.locator("#calendar-detail")
            expect(detail.locator(".calendar-event")).to_have_count(14)
            expect(detail.locator(".calendar-event").last).to_contain_text("겨울 행사 14")
            # A newly invalid snapshot clears the open detail and leaves the current month's date grid.
            payload["monthlyCalendar"] = {**january, "month": "2027-04"}
            page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(detail).to_be_hidden()
            expect(detail.locator(".calendar-events")).to_be_empty()
            expect(calendar.get_by_role("button", name="닫기")).to_be_focused()
            expect(calendar.locator(".calendar-days button")).to_have_count(0)
            expect(calendar.locator(".calendar-days > li")).to_have_count(31)
            payload["monthlyCalendar"] = january
            page.evaluate("window.dispatchEvent(new Event('online'))")
            trigger.press("Enter")
            expect(detail.locator(".calendar-event")).to_have_count(14)
            payload.update(state="AUTH_REQUIRED", complete=False, checkedAt=None, publishedAt=None)
            page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(detail).to_be_hidden()
            expect(calendar.get_by_role("status")).to_have_text("키즈노트 재인증 필요")
            expect(calendar.locator(".calendar-days > li, .calendar-event")).to_have_count(0)
            expect(detail.locator("h2")).to_be_empty()
            expect(calendar.get_by_role("button", name="닫기")).to_be_focused()
            context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_public_pages_shell_never_exposes_private_controls_or_requests(tmp_path):
    server = start_server(ROOT / "web", store={"items": []}, state_file=tmp_path / "state.json", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for width, height in [(1280, 800), (1024, 640)]:
                ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True,
                                          service_workers="allow", timezone_id="Asia/Seoul")
                ctx.route("https://**/*", lambda route: route.abort())
                private_requests = []
                ctx.on("request", lambda request: private_requests.append(request.url)
                       if "/api/supplies/" in request.url else None)
                page = ctx.new_page()
                page.clock.install(time=datetime(2026, 11, 20, 22, tzinfo=timezone.utc))
                page.goto(origin)
                page.wait_for_function("navigator.serviceWorker.controller !== null")
                expect(page.locator("#cards-grid .step-card")).to_have_count(4)
                expect(page.locator("#supplies-button")).to_be_hidden()
                expect(page.locator("#calendar-button")).to_be_hidden()
                expect(page.locator("#calendar-dialog")).to_be_hidden()
                expect(page.locator(".calendar-days > li, #calendar-detail .calendar-event")).to_have_count(0)
                expect(page.locator("#supplies-dialog")).not_to_be_visible()
                assert page.locator("html").get_attribute("data-supplies-enabled") != "true"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                box = page.locator("#parent-lock-btn").bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.mouse.down()
                page.clock.fast_forward(3100)
                page.mouse.up()
                expect(page.locator("#parent-dialog")).to_be_visible()
                expect(page.locator("#shell-release")).to_have_text("공개 보드 · v43")
                expect(page.locator("#shell-status")).to_have_text("최신 버전")
                expect(page.locator("#shell-status")).to_be_in_viewport()
                expect(page.locator("#supplies-details")).to_be_hidden()
                expect(page.locator("#supplies-login")).to_be_hidden()
                page.locator('[data-theme-choice="babyshark"]').click()
                expect(page.locator("html")).to_have_attribute("data-theme", "babyshark")
                assert_clock_numeral_positions(page.locator("#clock-face"))
                page.locator('[data-theme-choice="pororo"]').click()
                page.locator("#input-child-name").fill("사용자 호칭")
                page.locator("#btn-save-close").click()
                expect(page.locator("#parent-dialog")).to_be_hidden()
                page.reload()
                expect(page.locator("html")).to_have_attribute("data-theme", "pororo")
                assert_clock_numeral_positions(page.locator("#clock-face"))
                assert page.evaluate("""async () => {
                  const release = document.querySelector('meta[name="family-dashboard-release"]').content;
                  const { readState } = await import('./routine_store.js?release=' + release);
                  return (await readState()).preferences.childName;
                }""") == "사용자 호칭"
                assert private_requests == []
                ctx.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_supplies_below_settings_with_service_worker_and_safe_fallbacks(tmp_path):
    fixture = json.loads((ROOT / "tests/fixtures/supplies-today.json").read_text(encoding="utf-8"))
    eligible_events = [
        {"date": "2026-11-03", "title": "낙엽 놀이", "audience": "AGE_ONE", "time": "10:00"},
        {"date": "2026-11-03", "title": "동화 산책", "audience": "INCLUDES_ONE"},
        {"date": "2026-11-12", "title": "가족 음악회", "audience": "SHARED"},
        {"date": "2026-11-19", "title": "합동 체육 놀이", "audience": "UNCONFIRMED",
         "ageOneParticipation": "CONFIRMED", "time": "10:00"},
    ]
    excluded_events = [
        {"date": "2026-11-03", "title": "큰 반 소풍", "audience": "OTHER"},
        {"date": "2026-11-03", "title": "예시반 특별 활동", "audience": "UNCONFIRMED"},
        {"date": "2026-11-20", "title": "숲 체험", "audience": "OTHER"},
        {"date": "2026-11-26", "title": "예시반 미술 활동", "audience": "UNCONFIRMED"},
    ]
    fixture["monthlyCalendar"] = {"month": "2026-11", "status": "AVAILABLE", "events": [*excluded_events, *eligible_events]}
    fixture["nextMonthlyCalendar"] = {"month": "2026-12", "status": "AVAILABLE", "events": [
        {"date": "2026-12-07", "title": "박물관 견학", "audience": "SHARED"}]}
    fixture["items"] = [
        {**fixture["items"][0], "label": f"준비물 {i} " + "긴 한글 이름 " * 8, "condition": "등원하는 날"}
        for i in range(20)
    ]
    shell = tmp_path / "web"
    shutil.copytree(ROOT / "web", shell)
    html = shell / "index.html"
    html.write_text(html.read_text(encoding="utf-8").replace('<html ', '<html data-supplies-enabled="true" ', 1), encoding="utf-8")
    server = start_server(shell, store={"items": []}, state_file=tmp_path / "state.json", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    endpoint = origin + "api/supplies/today"
    response = {"status": 200, "json": fixture}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, has_touch=True,
                                      service_workers="allow", timezone_id="Asia/Seoul")
            ctx.route("https://**/*", lambda route: route.abort())
            ctx.route("https://api.open-meteo.com/**", lambda route: route.fulfill(json={
                "current": {"time": "2026-11-21T07:00", "temperature_2m": 9, "weather_code": 0},
                "daily": {"time": ["2026-11-21", "2026-11-22"], "weather_code": [0, 3],
                          "temperature_2m_min": [6, -2], "temperature_2m_max": [13, 8]},
                "hourly": {"time": ["2026-11-21T09:00", "2026-11-21T16:00", "2026-11-22T09:00"],
                           "temperature_2m": [10, 13, 25], "apparent_temperature": [8, 11, 24],
                           "precipitation_probability": [0, 80, 99]},
            }))
            ctx.route("https://air-quality-api.open-meteo.com/**", lambda route: route.fulfill(json={}))
            ctx.route(endpoint, lambda route: route.fulfill(headers={"Cache-Control": "no-store"}, **response))
            page = ctx.new_page()
            page.clock.install(time=datetime(2026, 11, 20, 21, 59, tzinfo=timezone.utc))
            page.clock.pause_at(datetime(2026, 11, 20, 22, tzinfo=timezone.utc))
            page.goto(origin)
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            status = page.locator("#supplies-status")
            button = page.get_by_role("button", name="키즈노트", exact=True)
            dialog = page.get_by_role("dialog", name="키즈노트", exact=True)
            calendar_button = dialog.get_by_role("button", name="월간 일정표", exact=True)
            calendar = page.get_by_role("dialog", name="월간 일정표", exact=True)
            expect(status).to_contain_text("전체 20개")
            expect(button).to_be_enabled()
            expect(button).to_have_accessible_description("오늘 표시할 준비물이 있습니다. 상세 내용을 확인해 주세요.")
            assert button.evaluate("el => getComputedStyle(el).boxShadow") != "none"
            expect(page.get_by_text("준비물 19", exact=False)).to_be_hidden()
            clock = page.locator("#clock-face")
            expect(clock).to_have_attribute("aria-label", "현재 시각 오전 7:00")
            assert_clock_numeral_positions(clock)
            assert clock.evaluate("""el => [
                el.style.getPropertyValue('--hour-angle'),
                el.style.getPropertyValue('--minute-angle'),
                el.style.getPropertyValue('--second-angle')
            ]""") == ["210deg", "0deg", "0deg"]
            expect(clock).to_have_css("border-top-width", "0px")
            expect(clock).to_have_css("background-color", "rgba(0, 0, 0, 0)")
            expect(clock).to_have_css("box-shadow", "none")
            expect(clock.locator("#header-mascot svg, #header-mascot img")).to_have_css("filter", re.compile(r"^drop-shadow"))
            expect(clock.locator(".clock-hour")).to_have_css("background-color", "rgb(0, 0, 0)")
            expect(clock.locator(".clock-minute")).to_have_css("background-color", "rgb(0, 0, 0)")
            expect(clock.locator(".clock-second")).to_have_css("background-color", "rgb(191, 24, 37)")
            page.clock.fast_forward(1000)
            assert clock.evaluate("el => el.style.getPropertyValue('--second-angle')") == "6deg"
            page.clock.resume()
            expect(page.locator(".weather-zone #date-pill")).to_have_text("2026년 11월 21일 토요일")
            expect(page.locator(".weather-zone #date-pill")).to_have_attribute("datetime", "2026-11-21")
            expect(page.locator("#weather-cond")).not_to_contain_text("상일동")
            expect(page.locator("#weather-range")).to_have_text(re.compile(r"^최저 -?\d+° · 최고 -?\d+°$"))
            expect(page.locator("#tomorrow-condition")).to_contain_text("흐림")
            expect(page.locator("#tomorrow-date")).to_have_attribute("datetime", "2026-11-22")
            expect(page.locator("#tomorrow-low")).to_have_text("-2°")
            expect(page.locator("#tomorrow-high")).to_have_text("8°")
            expect(page.locator("#hourly-strip strong").nth(1)).to_have_text("—")
            expect(page.locator("#air-grade")).to_have_text("확인 불가")
            expect(page.locator("#commute-09")).to_have_text("등원 체감 8°C 0%")
            expect(page.locator("#commute-16")).to_have_text("하원 체감 11°C 80%")
            expect(page.locator(".weather-zone > .weather-footer").get_by_role("img", name="강수확률")).to_have_count(2)
            expect(page.locator(".weather-zone > .weather-footer")).not_to_contain_text("상일동")
            expect(page.locator(".weather-zone")).not_to_contain_text("겉옷 챙기기")
            expect(page.locator(".weather-zone > .weather-footer").get_by_role("link")).to_have_count(0)
            expect(page.locator("#hourly-strip strong").first).to_have_text("10°")
            assert button.locator("img").evaluate("el => el.complete && el.naturalWidth > 0")
            sizes = page.evaluate("""() => {
              const rect = s => document.querySelector(s).getBoundingClientRect().toJSON();
              return {header: rect('.header-band'), clock: rect('#clock-face'), button: rect('#supplies-button'),
                weather: rect('.weather-zone'), lock: rect('#parent-lock-btn'),
                air: rect('.air-badge'), now: rect('.weather-now'), hourly: rect('.weather-hourly'),
                tomorrow: rect('.weather-tomorrow'),
                width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight};
            }""")
            assert sizes["clock"]["right"] <= sizes["button"]["left"]
            assert sizes["clock"]["left"] - sizes["header"]["left"] <= 24
            assert sizes["clock"]["width"] >= 130 and sizes["button"]["width"] == 44
            assert sizes["weather"]["width"] == 630
            assert sizes["button"]["left"] == sizes["lock"]["left"]
            assert sizes["button"]["top"] >= sizes["lock"]["bottom"] + 8
            assert sizes["weather"]["right"] <= sizes["lock"]["left"]
            assert sizes["lock"]["left"] - sizes["weather"]["right"] <= 18
            assert page.locator(".header-actions > #parent-lock-btn + #supplies-button").count() == 1
            expect(page.locator(".header-actions button")).to_have_count(2)
            expect(page.locator(".header-actions #calendar-button")).to_have_count(0)
            assert page.locator(".weather-zone").evaluate("el => getComputedStyle(el).paddingInlineStart === getComputedStyle(el).paddingInlineEnd")
            expect(page.locator(".weather-zone")).to_have_css("border-top-width", "1px")
            assert sizes["button"]["height"] >= 44
            assert sizes["now"]["right"] <= sizes["hourly"]["left"]
            assert sizes["hourly"]["right"] <= sizes["tomorrow"]["left"]
            assert sizes["air"]["top"] >= sizes["tomorrow"]["bottom"]
            assert sizes["width"] <= 1280 and sizes["height"] <= 800
            for width, height in ((1024, 640), (961, 800), (390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                face = clock.bounding_box()
                assert_clock_numeral_positions(clock)
                assert face["x"] + face["width"] <= button.bounding_box()["x"]
                expect(page.locator("#calendar-button")).to_be_hidden()
            page.set_viewport_size({"width": 1280, "height": 800})
            screenshot_dir = os.environ.get("FAMILY_SUPPLIES_SCREENSHOT_DIR")
            if screenshot_dir:
                page.screenshot(path=Path(screenshot_dir) / "kidsnote-active-1280x800.png")

            button.tap()
            expect(calendar_button).to_have_text("월간 일정표")
            expect(calendar_button.locator("svg")).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            icon = calendar_button.bounding_box()
            assert icon["width"] >= 44 and icon["height"] >= 44 and icon["x"] + icon["width"] <= 390
            if screenshot_dir:
                page.screenshot(path=Path(screenshot_dir) / "kidsnote-detail-390x844.png")
            week_dates = dialog.locator("#week-days > li time")
            visible_dates = week_dates.all_text_contents()
            detail_body = dialog.locator(".dialog-body")
            scroll_top = detail_body.evaluate("el => { el.scrollTop = 120; return el.scrollTop; }")
            assert scroll_top > 0
            calendar_button.tap()
            expect(calendar).to_be_visible()
            page.keyboard.press("Escape")
            expect(calendar).to_be_hidden()
            expect(calendar_button).to_be_focused()
            expect(week_dates).to_have_text(visible_dates)
            assert detail_body.evaluate("el => el.scrollTop") == scroll_top
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            expect(button).to_be_focused()
            page.set_viewport_size({"width": 1280, "height": 800})
            button.tap()
            calendar_button.tap()
            expect(calendar).to_be_visible()
            expect(calendar.get_by_role("button", name="닫기")).to_be_focused()
            november = calendar.get_by_role("region", name="2026년 11월", exact=True)
            december_panel = calendar.get_by_role("region", name="2026년 12월", exact=True)
            detail = page.locator("#calendar-detail")
            calendar_days = calendar.locator(".calendar-days > li")
            expect(november.locator(".calendar-days > li")).to_have_count(30)
            expect(december_panel).to_have_count(0)
            expect(calendar_days).to_have_count(30)
            expect(calendar.locator(".calendar-date[aria-current=date]")).to_have_attribute("datetime", fixture["targetDate"])
            expect(november.locator(".calendar-preview").first).to_have_text("낙엽 놀이")

            def date_button(value):
                return calendar.locator(f'button[data-date="{value}"]')

            colors = []
            expect(date_button("2026-11-20")).to_have_count(0)
            expect(date_button("2026-11-26")).to_have_count(0)
            for event in excluded_events:
                expect(calendar).not_to_contain_text(event["title"])
            mixed_day = date_button("2026-11-03")
            expect(mixed_day.locator(".calendar-count")).to_have_text("2")
            expect(mixed_day).to_have_accessible_name("2026년 11월 3일 화요일 행사 2개 · 낙엽 놀이")
            mixed_day.press("Enter")
            expect(detail.locator(".calendar-event strong")).to_have_text(["낙엽 놀이", "동화 산책"])
            # Moving to a different date before the queued close event must keep that selection.
            page.evaluate("""async () => {
                const dialog = document.getElementById('calendar-detail');
                const closed = new Promise(resolve => dialog.addEventListener('close', resolve, {once: true}));
                dialog.close();
                document.querySelector('#calendar-months button[data-date="2026-11-12"]').focus();
                await closed;
            }""")
            expect(date_button("2026-11-12")).to_be_focused()
            labels = ["만 1세 전용", "만 1세 포함", "전체 공통", "대상 미확인 · 1세 참여 확인"]
            for event, label in zip(eligible_events, labels, strict=True):
                trigger = date_button(event["date"])
                trigger.press("Enter")
                entry = detail.locator(".calendar-event").filter(has_text=event["title"])
                expect(entry.locator("strong")).to_have_text(event["title"])
                expect(entry.locator(".calendar-audience")).to_have_text(label)
                if "time" in event:
                    expect(entry.locator("time")).to_have_text(event["time"])
                else:
                    expect(entry.locator("time")).to_have_count(0)
                colors.append(entry.evaluate("el => getComputedStyle(el).backgroundColor"))
                page.keyboard.press("Escape")
                expect(trigger).to_be_focused()
            assert len(set(colors[:3])) == 3

            dense_events = [
                {"date": "2026-11-03", "title": f"가을 미술 활동 {i + 1} · 나뭇잎으로 우리 동네 꾸미기",
                 "audience": "INCLUDES_ONE", "time": f"10:{i:02d}"} for i in range(12)
            ]
            dense_events[-1].update(ageOneParticipation="CONFIRMED", preparations=[{"label": "어린이 위생장갑"}])
            response.update(json={**fixture, "monthlyCalendar": {**fixture["monthlyCalendar"],
                                  "events": [*fixture["monthlyCalendar"]["events"], *dense_events]}})
            page.clock.fast_forward(901000)
            trigger = date_button("2026-11-03")
            expect(trigger).to_have_accessible_name("2026년 11월 3일 화요일 행사 14개 · 낙엽 놀이")
            assert_calendar_fit(page, calendar, "2026-11-30", screenshot_dir, "overview")
            for width, height, scale in [(1280, 800, 100), (1024, 640, 200), (390, 844, 200)]:
                page.set_viewport_size({"width": width, "height": height})
                trigger.press("Enter")
                page.evaluate("scale => document.documentElement.style.fontSize = scale + '%'", scale)
                expect(detail).to_have_accessible_name("2026년 11월 3일 화요일")
                expect(detail.get_by_role("button", name="닫기")).to_be_focused()
                agenda = detail.get_by_role("list", name="2026년 11월 3일 화요일 행사 14개")
                expect(agenda.locator(":scope > li")).to_have_count(14)
                body = detail.get_by_role("region")
                body.press("End")
                last = agenda.locator(".calendar-event").last
                expect(last.get_by_text("사용 예정 · 제출일 미확인")).to_be_in_viewport()
                expect(last.locator("strong")).to_have_text(dense_events[-1]["title"])
                expect(last.locator("time")).to_have_text("10:11")
                expect(last.locator(".calendar-audience")).to_have_text("만 1세 포함 · 1세 참여 확인")
                expect(last).to_contain_text("어린이 위생장갑")
                assert body.evaluate("el => el.scrollWidth - el.clientWidth <= 1")
                with page.expect_response(endpoint):
                    page.clock.fast_forward(901000)
                expect(body).to_be_focused()
                expect(last.get_by_text("사용 예정 · 제출일 미확인")).to_be_in_viewport()
                if screenshot_dir:
                    page.screenshot(path=Path(screenshot_dir) / f"calendar-detail-14-{width}x{height}-{scale}.png")
                page.keyboard.press("Escape")
                expect(trigger).to_be_focused()
                page.evaluate("document.documentElement.style.removeProperty('font-size')")

            confirmed = eligible_events[-1]
            untimed = {key: value for key, value in confirmed.items() if key != "time"}
            response.update(json={**fixture, "monthlyCalendar": {**fixture["monthlyCalendar"], "events": [untimed]}})
            page.clock.fast_forward(901000)
            confirmed_day = date_button(confirmed["date"])
            confirmed_day.tap()
            expect(detail).to_contain_text(confirmed["title"])
            expect(detail.locator(".calendar-event time")).to_have_count(0)
            response.update(json=fixture)
            page.clock.fast_forward(901000)
            expect(detail.locator(".calendar-event time")).to_have_text("10:00")
            detail.get_by_role("button", name="닫기").press("Enter")
            expect(confirmed_day).to_be_focused()
            page.keyboard.press("Escape")
            expect(calendar_button).to_be_focused()
            page.set_viewport_size({"width": 1280, "height": 800})
            calendar_button.press("Enter")
            calendar.get_by_role("button", name="닫기").press("Enter")
            expect(calendar_button).to_be_focused()

            activity = {"date": "2026-11-25", "title": "미술 놀이", "audience": "INCLUDES_ONE",
                        "preparations": [{"label": "원복착용"}, {"label": "운동화"}, {"label": "개인물병"},
                                         {"label": "앞치마", "dueDate": "2026-11-25"}]}
            verified = {"date": activity["date"], "title": "앞치마", "sourceDate": "2026-11-20",
                        "detail": "미술 놀이에 사용", "kind": "PREPARATION", "status": "VERIFIED"}
            saturday = {"date": "2026-11-07", "title": "토요 놀이", "audience": "AGE_ONE"}
            sunday = {"date": "2026-11-08", "title": "일요 놀이", "audience": "INCLUDES_ONE"}
            response.update(json={**fixture, "weekPreparations": [verified],
                                  "monthlyCalendar": {"month": "2026-11", "status": "NEEDS_REVIEW",
                                      "events": [*fixture["monthlyCalendar"]["events"], activity, saturday, sunday]}})
            page.clock.fast_forward(901000)
            supply_day = dialog.locator("#week-days > li").filter(has_text="앞치마")
            expect(supply_day.locator("time")).to_have_attribute("datetime", "2026-11-25")
            expect(supply_day).to_contain_text("미술 놀이 준비물 제출")
            expect(supply_day).not_to_contain_text(re.compile("확인 필요|제출일 미확인"))
            calendar_button.tap()
            expect(calendar.locator("#calendar-status")).to_be_hidden()
            date_button(activity["date"]).tap()
            activity_row = detail.locator(".calendar-event")
            expect(activity_row.locator(".activity-preparations li")).to_have_text(["앞치마제출일 2026-11-25"])
            expect(activity_row).not_to_contain_text(re.compile("확인 필요|제출일 미확인"))
            page.keyboard.press("Escape")
            for width, height in [(1280, 800), (390, 844)]:
                page.set_viewport_size({"width": width, "height": height})
                assert_calendar_weekend_styles(calendar)
                for value, label, color in [("2026-11-07", "만 1세 전용", colors[0]), ("2026-11-08", "만 1세 포함", colors[1])]:
                    date_button(value).tap()
                    event = detail.locator(".calendar-event")
                    expect(event).to_contain_text(label)
                    expect(event).to_have_css("background-color", color)
                    page.keyboard.press("Escape")
            page.set_viewport_size({"width": 1280, "height": 800})
            for state, message in [("NEEDS_REVIEW", "아직 확인된 행사가 없습니다"), ("AVAILABLE", "등록된 행사 없음"),
                                   ("PENDING", "월간 일정표 갱신 대기")]:
                response.update(json={**fixture, "monthlyCalendar": {"month": "2026-11", "status": state, "events": []}})
                page.clock.fast_forward(901000)
                expect(november.get_by_role("status")).to_have_text(message)
                expect(november.locator(".calendar-days > li")).to_have_count(30)
                expect(november.locator(".calendar-days button")).to_have_count(0)
                expect(december_panel).to_have_count(0)
            response.update(json={**fixture, "monthlyCalendar": {**fixture["monthlyCalendar"], "events": excluded_events}})
            page.clock.fast_forward(901000)
            expect(november.get_by_role("status")).to_have_text("확인된 1세 행사가 없습니다")
            expect(november.locator(".calendar-days button")).to_have_count(0)
            response.update(json={key: value for key, value in fixture.items() if key != "monthlyCalendar"})
            page.clock.fast_forward(901000)
            expect(november.get_by_role("status")).to_have_text("월간 일정표 미확인")
            expect(november.locator(".calendar-days > li")).to_have_count(30)
            expect(november.locator(".calendar-days button")).to_have_count(0)
            expect(december_panel).to_have_count(0)

            for invalid in (
                {"rawText": "비공개 원문"},
                {"month": "2026-12"},
                {"status": "PENDING"},
                {"events": [{**fixture["monthlyCalendar"]["events"][0], "time": "24:00"}]},
                {"events": [{**fixture["monthlyCalendar"]["events"][0], "rawText": "비공개 원문"}]},
                {"events": [{**fixture["monthlyCalendar"]["events"][0], "preparations": [{"label": "옷", "dueDate": "미정"}]}]},
            ):
                response.update(json={**fixture, "monthlyCalendar": {**fixture["monthlyCalendar"], **invalid}})
                with page.expect_response(endpoint):
                    page.clock.fast_forward(901000)
                expect(november.get_by_role("status")).to_have_text("월간 일정표 미확인")
                expect(november.locator(".calendar-days > li")).to_have_count(30)
                expect(november.locator(".calendar-days button")).to_have_count(0)
                expect(december_panel).to_have_count(0)
                expect(page.locator("#supplies-list li")).to_have_count(20)
            page.keyboard.press("Escape")
            expect(calendar_button).to_be_focused()
            page.keyboard.press("Escape")
            expect(button).to_be_focused()
            response.update(json=fixture)
            page.clock.fast_forward(901000)
            button.tap()
            expect(dialog).to_be_visible()
            close = dialog.get_by_role("button", name="닫기")
            expect(close).to_be_focused()
            today_items = dialog.get_by_role("list", name="오늘 챙길 물품").get_by_role("listitem")
            expect(today_items).to_have_count(20)
            expect(today_items.last).to_contain_text("등원하는 날")
            expect(today_items.last).to_contain_text(fixture["items"][0]["sourceDate"])
            if screenshot_dir:
                page.screenshot(path=Path(screenshot_dir) / "kidsnote-detail-1280x800.png")
            close.tap()
            expect(dialog).to_be_hidden()
            expect(button).to_be_focused()

            lock = page.locator("#parent-lock-btn")
            lock.dispatch_event("pointerdown", {"pointerId": 1, "pointerType": "touch", "button": 0})
            page.clock.fast_forward(3100)
            expect(page.locator("#parent-dialog")).to_have_attribute("open", "")
            expect(status).to_be_visible()
            page.keyboard.press("Escape")

            for count in (0, 1, 3):
                response.update(json={**fixture, "items": fixture["items"][:count],
                                      "state": "READY" if count else "EMPTY"})
                page.clock.fast_forward(901000)
                expect(status).to_contain_text(f"전체 {count}개" if count else "준비물 없음")
                expect(page.locator("#supplies-list li")).to_have_count(count)
                assert page.locator(".weather-zone").bounding_box()["width"] == sizes["weather"]["width"]
                if count:
                    expect(button).to_have_class(re.compile(r"\bhas-items\b"))
                else:
                    expect(button).to_be_enabled()
                    assert button.evaluate("el => getComputedStyle(el).boxShadow") == "none"
                    if screenshot_dir:
                        page.screenshot(path=Path(screenshot_dir) / "kidsnote-inactive-1280x800.png")
                    button.tap()
                    expect(dialog.get_by_role("status")).to_contain_text("준비물 없음")
                    expect(dialog.locator("#supplies-list")).to_be_hidden()
                    dialog.get_by_role("button", name="닫기").tap()
                    expect(button).to_be_focused()

            bulletin = {"status": "VERIFIED", "date": "2026-11-24", "detail": "10시 시작",
                        "sourceDate": "2026-11-20"}
            activity = {**bulletin, "kind": "PREPARATION", "title": "체험 활동 준비", "detail": "여벌 옷 지참"}
            apron = {**activity, "title": "미술 앞치마", "detail": "소매 있는 앞치마",
                     "date": "2026-11-27", "status": "REVIEW_REQUIRED"}
            prior = {**activity, "title": "도서 반납", "detail": "빌린 책 지참",
                     "date": "2026-11-19", "sourceDate": "2026-11-17"}
            saturday = {**activity, "title": "토요 활동 준비", "date": "2026-11-28"}
            bulletins = [
                {**bulletin, "kind": "EVENT", "title": "인형극"},
                {**bulletin, "kind": "INFORMATION", "title": "출입구 변경",
                 "status": "REVIEW_REQUIRED", "detail": "등원 시 정문 이용"},
                activity, apron, saturday,
                {**bulletin, "kind": "PREPARATION", "title": "날짜 미정 준비", "date": None, "status": "REVIEW_REQUIRED"},
                {**bulletin, "kind": "EVENT", "title": "산책", "date": "2026-11-23"},
            ]
            response.update(json={**fixture, "items": fixture["items"][:1], "bulletins": bulletins,
                                  "weekPreparations": [prior, activity, apron, saturday]})
            page.clock.fast_forward(901000)
            expect(status).to_contain_text("전체 1개")
            button.tap()
            preparation = dialog.get_by_role("region", name="준비물", exact=True)
            events = dialog.get_by_role("region", name="일정", exact=True)
            information = dialog.get_by_role("region", name="특이사항", exact=True)
            expect(dialog.locator("#kidsnote-date")).to_have_attribute("datetime", fixture["targetDate"])
            expect(dialog.get_by_role("status")).to_contain_text("오늘 준비물 1개")
            week = dialog.locator("#kidsnote-week")
            grid = week.locator("#week-days")
            days = grid.locator(":scope > li")
            upcoming = preparation.get_by_role("list", name="예정된 준비")
            review_item = upcoming.get_by_role("listitem").filter(has_text="미술 앞치마")

            def expect_week_dates(first_day):
                expect(days).to_have_count(5)
                expect(days.locator("time")).to_have_text(
                    [f"11/{first_day + offset} ({name})" for offset, name in enumerate("월화수목금")]
                )
                for offset in range(5):
                    expect(days.nth(offset).locator("time")).to_have_attribute("datetime", f"2026-11-{first_day + offset}")

            expect(week).to_be_visible()
            expect(week.get_by_role("button")).to_have_count(0)
            expect(week.locator("#week-range")).to_have_count(0)
            expect_week_dates(23)
            expect(week.locator('[aria-current="date"]')).to_have_count(0)
            for offset in (0, 2, 3):
                expect(days.nth(offset)).to_contain_text("등록된 안내 없음")
            expect(days.nth(4)).to_contain_text("등록된 안내 없음")
            expect(days.nth(1)).to_contain_text("체험 활동 준비")
            expect(days.nth(1)).to_contain_text("여벌 옷 지참")
            expect(days.nth(1)).not_to_contain_text("확인 필요")
            expect(week).not_to_contain_text("미술 앞치마")
            expect(review_item).to_have_count(0)
            expect(upcoming).not_to_contain_text("날짜 미정 준비")
            expect(upcoming).to_contain_text("토요 활동 준비")
            expect(week).not_to_contain_text("토요 활동 준비")
            for title in ("준비물 0", "인형극", "산책", "출입구 변경"):
                expect(week).not_to_contain_text(title)
            expect(grid).not_to_contain_text("도서 반납")
            expect(upcoming).not_to_contain_text("도서 반납")
            expect(dialog).to_have_css("font-family", re.compile(r'^"Pretendard Variable",'))
            expect(preparation.get_by_role("heading", name="준비물", exact=True)).to_have_css("font-weight", "700")
            note = information.get_by_text("등원 시 정문 이용")
            expect(note).to_have_css("font-weight", "400")
            assert note.evaluate("el => parseFloat(getComputedStyle(el).letterSpacing) / parseFloat(getComputedStyle(el).fontSize)") == -0.02
            expect(preparation.get_by_role("list", name="오늘 챙길 물품")).to_contain_text("1개")
            expect(preparation.get_by_role("list", name="예정된 준비")).to_contain_text("여벌 옷 지참")
            expect(events.get_by_role("listitem").first).to_contain_text("산책")
            expect(events.get_by_role("listitem").last.locator("time")).to_have_attribute("datetime", "2026-11-24")
            expect(information.get_by_role("listitem")).to_contain_text("확인 필요")
            expect(information.get_by_role("listitem")).to_contain_text("등원 시 정문 이용")
            assert preparation.bounding_box()["y"] == events.bounding_box()["y"] == information.bounding_box()["y"]
            boxes = [day.bounding_box() for day in days.all()]
            assert all(a["y"] == b["y"] and a["x"] + a["width"] <= b["x"] for a, b in zip(boxes, boxes[1:]))
            if screenshot_dir:
                page.screenshot(path=Path(screenshot_dir) / "kidsnote-categories-landscape.png")
            page.set_viewport_size({"width": 800, "height": 1280})
            assert preparation.bounding_box()["y"] < events.bounding_box()["y"] < information.bounding_box()["y"]
            if screenshot_dir:
                page.screenshot(path=Path(screenshot_dir) / "kidsnote-categories-portrait.png")
            response.update(json={**response["json"], "weekPreparations": []})
            page.clock.fast_forward(901000)
            expect(days.get_by_text("등록된 안내 없음", exact=True)).to_have_count(5)
            expect(grid).not_to_contain_text("체험 활동 준비")
            expect(week).not_to_contain_text("미술 앞치마")
            expect(upcoming).to_contain_text("체험 활동 준비")
            expect(upcoming).not_to_contain_text("미술 앞치마")
            page.set_viewport_size({"width": 390, "height": 500})
            boxes = [day.bounding_box() for day in days.all()]
            assert all(a["x"] == b["x"] and a["y"] + a["height"] <= b["y"] for a, b in zip(boxes, boxes[1:]))
            body = dialog.locator(".dialog-body")
            assert body.evaluate("el => el.scrollWidth === el.clientWidth && el.scrollHeight > el.clientHeight")
            box = body.bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] - 20
            cdp = ctx.new_cdp_session(page)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            for delta in range(20, 141, 20):
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y - delta}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_function("document.querySelector('#supplies-dialog .dialog-body').scrollTop > 0", timeout=3000)
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            expect(button).to_be_focused()
            page.set_viewport_size({"width": 1280, "height": 800})

            response.update(json={**fixture, "items": [], "state": "NEEDS_REVIEW",
                                  "complete": False, "reasonCode": "NO_RESULT_EVIDENCE",
                                  "checkedAt": None, "publishedAt": None, "deadlineState": "MISSED"})
            page.clock.fast_forward(901000)
            expect(status).to_have_text("확인 필요")
            expect(button).not_to_have_class(re.compile(r"\bhas-items\b"))
            button.tap()
            expect(dialog.get_by_role("status")).to_contain_text("확인이 아직 끝나지 않았어요")
            expect(dialog.get_by_role("status")).not_to_contain_text("준비물 없음")
            page.keyboard.press("Escape")

            response.update(json={**fixture, "items": [], "state": "AUTH_REQUIRED", "complete": False,
                                  "checkedAt": None, "publishedAt": None, "deadlineState": "MISSED"})
            page.clock.fast_forward(901000)
            expect(status).to_contain_text("키즈노트 재인증 필요")
            button.tap()
            expect(dialog.get_by_role("status")).to_contain_text("보호자가 키즈노트 인증을 확인해 주세요")
            expect(dialog.get_by_role("link", name="가족 보드 로그인")).to_be_hidden()
            calendar_button.tap()
            expect(calendar.get_by_role("status")).to_have_text("키즈노트 재인증 필요")
            expect(page.locator(".calendar-days > li")).to_have_count(0)
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")

            response.update(json={**fixture, "items": [], "state": "NEEDS_REVIEW",
                                  "complete": False, "reasonCode": "DAILY_DECISION_BLOCKED",
                                  "checkedAt": None, "publishedAt": None, "deadlineState": "MISSED",
                                  "guardianConfirmation": {"source": "GUARDIAN", "sourceDate": "2026-11-20"},
                                  "dailyAssessment": {"blockers": ["SOURCE_PROOF_MISSING"],
                                                      "documentIssues": {"unread": 0, "detailUnverified": 0,
                                                                         "attachmentUnverified": 0,
                                                                         "instructionsUnverified": 1}}})
            page.clock.fast_forward(901000)
            button.tap()
            expect(dialog.get_by_role("status")).to_contain_text("준비물 없음 (보호자 확인)")
            expect(status).to_have_text("준비물 없음 (보호자 확인)")
            expect(dialog.get_by_role("status")).not_to_contain_text(re.compile("자동 판정|마감|미등록|SOURCE_PROOF"))
            page.keyboard.press("Escape")

            response.update(json={**fixture, "items": fixture["items"][:1], "state": "NEEDS_REVIEW",
                                  "complete": False, "reasonCode": "PLANNED_RECHECK_PENDING",
                                  "checkedAt": "2026-11-19T20:21:00Z", "publishedAt": None, "deadlineState": "MISSED"})
            page.clock.fast_forward(901000)
            expect(status).to_contain_text("확인 필요")
            expect(status).to_contain_text("11/20 05:21 확인")
            expect(status).not_to_contain_text("마감")
            expect(page.locator("#supplies-list li")).to_have_count(0)
            button.tap()
            expect(dialog.locator("#supplies-dialog-status")).to_contain_text("확인 필요")
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()

            response.update(json={**fixture, "bulletins": [activity, apron]})
            page.clock.fast_forward(901000)
            expect(status).to_contain_text("전체 20개")
            # Same-day failure retains the verified list and its original timestamp.
            response.update(status=503, json={})
            page.clock.fast_forward(901000)
            expect(status).to_contain_text("이전 확인 결과")
            expect(status).to_contain_text("05:27 확인")
            button.tap()
            expect(dialog).to_be_visible()
            # A family auth failure immediately removes every copy of the items.
            expect(days.nth(1)).to_contain_text("여벌 옷 지참")
            expect(review_item).to_have_count(0)
            calendar_button.tap()
            expect(calendar).to_contain_text("낙엽 놀이")
            date_button("2026-11-03").tap()
            expect(detail).to_contain_text("동화 산책")
            response.update(status=401, json={})
            page.clock.fast_forward(901000)
            expect(status).to_have_text("가족 보드 로그인 필요")
            expect(page.locator("#calendar-button")).to_be_hidden()
            expect(page.locator(".calendar-days > li, #calendar-detail .calendar-event")).to_have_count(0)
            expect(detail).to_be_hidden()
            expect(detail.locator("h2")).to_be_empty()
            expect(calendar.get_by_role("status")).to_have_text("가족 보드 로그인 필요")
            page.keyboard.press("Escape")
            expect(close).to_be_focused()
            expect(week).to_be_hidden()
            expect(days).to_have_count(0)
            expect(review_item).to_have_count(0)
            expect(page.locator("#supplies-list li")).to_have_count(0)
            expect(dialog.get_by_role("status")).to_have_text("가족 보드 로그인 필요")
            expect(dialog.get_by_role("link", name="가족 보드 로그인")).to_be_visible()
            expect(page.locator("#supplies-button")).not_to_have_class(re.compile(r"\bhas-items\b"))
            page.keyboard.press("Escape")

            monday = "2026-11-23"
            page.clock.set_system_time(datetime(2026, 11, 22, 22, tzinfo=timezone.utc))
            response.update(status=200, json={**fixture, "targetDate": monday, "serverNow": "2026-11-22T22:00:00Z",
                                              "checkedAt": "2026-11-22T20:27:00Z", "publishedAt": "2026-11-22T20:29:00Z",
                                              "evaluatedAt": "2026-11-22T22:00:00Z",
                                              "items": [{**fixture["items"][0], "applicableDate": monday, "label": "물통"}]})
            page.clock.fast_forward(901000)
            expect(status).to_contain_text("전체 1개")
            button.tap()
            expect_week_dates(23)
            expect(days.locator('[aria-current="date"]')).to_have_attribute("datetime", monday)
            expect(days.first).to_contain_text("오늘")
            expect(days.first).to_contain_text("물통 1개")
            expect(days.first).to_contain_text("등원하는 날")
            current_item = response["json"]["items"][0]
            response["json"]["items"] = [{**current_item, "label": label}
                                         for label in ["원복", "운동화", "개인 물병", "미술 앞치마"]]
            page.clock.fast_forward(901000)
            expect(days.first.locator("strong")).to_have_text(["미술 앞치마 1개"])
            expect(dialog.locator("#supplies-list li strong")).to_have_text(["미술 앞치마"])
            expect(dialog.locator("#kidsnote-state")).to_have_text("오늘 준비물 1개")
            response["json"]["items"] = [{**current_item, "label": "원복착용 및 운동화 착용, 개인물병"}]
            page.clock.fast_forward(901000)
            expect(dialog.locator("#supplies-list li")).to_have_count(0)
            expect(dialog.locator("#kidsnote-state")).to_have_text("표시할 필수 준비물 없음")
            expect(button).not_to_have_class(re.compile(r"\bhas-items\b"))
            response["json"]["items"] = [current_item]
            page.clock.fast_forward(901000)
            calendar_button.tap()
            expect(calendar).to_contain_text("낙엽 놀이")
            response.update(status=503, json={})
            page.clock.fast_forward(18 * 60 * 60 * 1000)
            expect(status).to_contain_text("연결 후 확인")
            expect(calendar.get_by_role("status")).to_contain_text("연결 후 확인")
            expect(calendar_days).to_have_count(0)
            page.keyboard.press("Escape")
            expect(close).to_be_focused()
            expect(dialog.get_by_role("status")).to_contain_text("연결 후 확인")
            page.keyboard.press("Escape")
            expect(button).to_be_focused()
            expect(page.locator("#supplies-list li")).to_have_count(0)
            expect(button).not_to_have_class(re.compile(r"\bhas-items\b"))
            keys = page.evaluate("""async () => {
              const entries = await Promise.all((await caches.keys()).map(async k => (await caches.open(k)).keys()));
              return entries.flat().map(r => r.url);
            }""")
            release = page.locator('meta[name="family-dashboard-release"]').get_attribute("content")
            assert origin + f"supplies.js?release={release}" in keys
            assert origin + f"kidsnote_app_icon.svg?release={release}" in keys
            assert all("/api/" not in url and "/cdn-cgi/" not in url for url in keys)

            ctx.unroute(endpoint)
            ctx.set_offline(True)
            page.reload(wait_until="domcontentloaded")
            expect(clock).to_be_visible()
            assert page.evaluate("""async () => {
                const faces = await document.fonts.load('700 20px "Pretendard Offline"', '준비물');
                return faces.length === 1 && faces[0].status === "loaded";
            }""")
            expect(status).to_contain_text("연결 후 확인")
            expect(page.locator("#supplies-list li")).to_have_count(0)
            button.tap()
            expect(dialog.get_by_role("status")).to_contain_text("연결 후 확인")
            page.keyboard.press("Escape")

            ctx.route(endpoint, lambda route: route.fulfill(status=404))
            ctx.set_offline(False)
            page.reload(wait_until="domcontentloaded")
            expect(status).to_contain_text("연결 후 확인")
            expect(button).to_be_visible()
            expect(button).to_be_enabled()
            expect(button).not_to_have_class(re.compile(r"\bhas-items\b"))

            # The school week crosses New Year, but the monthly view follows the December KST target.
            ctx.unroute(endpoint)
            year_activity = {"date": "2027-01-01", "title": "김장 활동", "audience": "SHARED",
                             "ageOneParticipation": "CONFIRMED", "preparations": [
                                 {"label": "어린이 위생장갑"}, {"label": "앞치마", "dueDate": "2026-12-31"}]}
            year_end = {**fixture, "targetDate": "2026-12-31", "serverNow": "2026-12-30T15:01:00Z",
                        "items": [], "state": "NEEDS_REVIEW", "complete": False, "deadlineState": "PENDING",
                        "checkedAt": None, "publishedAt": None, "nextMonthlyCalendar": {
                            "month": "2027-01", "status": "AVAILABLE",
                            "events": [year_activity, {"date": "2027-01-04", "title": "새해 놀이", "audience": "SHARED"}]}}
            del year_end["monthlyCalendar"]
            away = browser.new_context(timezone_id="America/Los_Angeles", has_touch=True)
            away.route("https://**/*", lambda route: route.abort())
            away.route(endpoint, lambda route: route.fulfill(json=year_end))
            year_page = away.new_page()
            year_page.clock.install(time=datetime(2026, 12, 30, 15, 1, tzinfo=timezone.utc))
            year_page.goto(origin)
            year_page.locator("#supplies-button").tap()
            year_days = year_page.locator("#week-days > li")
            expect(year_days.locator('[aria-current="date"]')).to_have_attribute("datetime", "2026-12-31")
            assert year_page.evaluate("new Date().getDate()") == 30
            expect(year_days.first.locator("time")).to_have_attribute("datetime", "2026-12-28")
            expect(year_days.last.locator("time")).to_have_attribute("datetime", "2027-01-01")
            expect(year_days.nth(3).locator(".week-activity")).to_contain_text("김장 활동 준비물 제출")
            expect(year_days.nth(3).locator(".week-activity")).to_contain_text("앞치마")
            expect(year_days.nth(3).locator(".week-activity")).not_to_contain_text("위생장갑")
            expect(year_days.last.locator(".week-activity")).to_have_count(0)
            expect(year_days.last).not_to_contain_text("앞치마")
            expect(year_page.locator("#kidsnote-week")).not_to_contain_text("위생장갑")
            expect(year_page.locator("#supplies-list li")).to_have_count(0)
            if screenshot_dir:
                year_page.screenshot(path=Path(screenshot_dir) / "school-week-year-end.png")
            year_page.locator("#calendar-button").tap()
            year_calendar = year_page.locator("#calendar-dialog")
            expect(year_calendar.get_by_role("region", name="2026년 12월").get_by_role("status")).to_have_text("월간 일정표 미확인")
            expect(year_calendar.get_by_role("region", name="2027년 1월", exact=True)).to_have_count(0)
            expect(year_calendar.locator(".calendar-days > li")).to_have_count(31)
            expect(year_calendar.locator(".calendar-days button")).to_have_count(0)
            expect(year_calendar).not_to_contain_text("새해 놀이")
            year_page.keyboard.press("Escape")
            expect(year_page.locator("#calendar-button")).to_be_focused()
            year_page.keyboard.press("Escape")
            expect(year_page.locator("#supplies-button")).to_be_focused()

            # The open board switches at 20:00 in Seoul while the device still reads Friday.
            year_end.update(targetDate="2027-01-01", serverNow="2027-01-01T10:59:58Z", state="NEEDS_REVIEW",
                            complete=False, deadlineState="MISSED", checkedAt=None, publishedAt=None,
                            monthlyCalendar=year_end.pop("nextMonthlyCalendar"))
            year_page.clock.set_system_time(datetime(2027, 1, 1, 10, 59, 58, tzinfo=timezone.utc))
            year_page.reload()
            year_page.locator("#supplies-button").tap()
            expect(year_days.last.locator("time")).to_have_attribute("aria-current", "date")
            expect(year_days.last).to_contain_text("확인 필요")
            expect(year_days.last).not_to_contain_text("준비물 없음")
            expect(year_days.last).not_to_contain_text("어린이 위생장갑")
            expect(year_page.locator("#supplies-list li")).to_have_count(0)
            year_page.clock.fast_forward(3000)
            expect(year_days.first.locator("time")).to_have_attribute("datetime", "2027-01-04")
            expect(year_days.last.locator("time")).to_have_attribute("datetime", "2027-01-08")
            expect(year_page.locator("#kidsnote-date")).to_have_attribute("datetime", "2027-01-01")
            expect(year_days.locator('[aria-current="date"]')).to_have_count(0)
            year_page.clock.set_system_time(datetime(2027, 1, 1, 14, 59, 40, tzinfo=timezone.utc))
            year_end.update(targetDate="2027-01-02", serverNow="2027-01-01T15:00:11Z")
            year_page.clock.fast_forward(31000)
            expect(year_page.locator("#kidsnote-date")).to_have_attribute("datetime", "2027-01-02")
            expect(year_days.first.locator("time")).to_have_attribute("datetime", "2027-01-04")
            expect(year_days.last.locator("time")).to_have_attribute("datetime", "2027-01-08")
            expect(year_days.locator('[aria-current="date"]')).to_have_count(0)
            assert year_page.evaluate("new Date().getDate()") == 1
            away.close()

            # A response initiated before midnight cannot put yesterday's list back on screen.
            ctx.unroute(endpoint)
            response.update(status=200, json={**fixture, "serverNow": "2026-11-21T14:59:57Z"})
            ctx.route(endpoint, lambda route: route.fulfill(**response))
            boundary = ctx.new_page()
            boundary.add_init_script("""(() => {
              const fetchWithoutDelay = window.fetch.bind(window);
              window.deferSupplies = true;
              window.fetch = async (...args) => {
                const res = await fetchWithoutDelay(...args);
                if (String(args[0]).endsWith('/api/supplies/today') && window.deferSupplies) {
                  await new Promise(resolve => { window.releaseSupplies = resolve; });
                  delete window.releaseSupplies;
                }
                return res;
              };
            })()""")
            boundary.clock.install(time=datetime(2026, 11, 21, 14, 59, 57, tzinfo=timezone.utc))
            boundary.goto(origin, wait_until="domcontentloaded")
            expect(boundary.locator("#tomorrow-low")).to_have_text("-2°")
            boundary.wait_for_function("typeof window.releaseSupplies === 'function'", timeout=5000)
            boundary.clock.fast_forward(6000)
            expect(boundary.locator("#tomorrow-condition")).to_have_text("예보 확인 불가")
            expect(boundary.locator("#tomorrow-range")).to_be_hidden()
            boundary.evaluate("() => { window.deferSupplies = false; window.releaseSupplies(); }")
            expect(boundary.locator("#supplies-status")).to_contain_text("연결 후 확인")
            expect(boundary.locator("#supplies-list li")).to_have_count(0)

            next_item = {**fixture["items"][0], "label": "물통", "applicableDate": "2026-11-22"}
            response.update(json={**fixture, "serverNow": "2026-11-21T15:00:35Z",
                                  "checkedAt": "2026-11-21T15:00:10Z", "publishedAt": "2026-11-21T15:00:20Z",
                                  "evaluatedAt": "2026-11-21T15:00:35Z",
                                  "targetDate": "2026-11-22", "items": [next_item]})
            boundary.clock.fast_forward(121000)
            expect(boundary.locator("#supplies-list li")).to_have_count(1)
            expect(boundary.get_by_role("button", name="키즈노트", exact=True)).to_be_enabled()
            boundary.evaluate("""() => {
              window.deferSupplies = true;
              Object.defineProperty(document, 'hidden', {configurable: true, value: true});
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
            ctx.unroute(endpoint)
            ctx.route(endpoint, lambda route: route.fulfill(status=302, headers={"Location": origin + "login"}))
            boundary.evaluate("""() => {
              Object.defineProperty(document, 'hidden', {configurable: true, value: false});
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
            boundary.wait_for_function("typeof window.releaseSupplies === 'function'", timeout=5000)
            expect(boundary.locator("#supplies-list li")).to_have_count(0)
            boundary.evaluate("() => window.releaseSupplies()")
            expect(boundary.locator("#supplies-status")).to_have_text("가족 보드 로그인 필요")

            # Midnight clears an already-open list and also guards a click before the next poll.
            ctx.unroute(endpoint)
            tomorrow_information = {"kind": "INFORMATION", "status": "VERIFIED", "date": "2026-11-22",
                                    "title": "출입구 임시 변경", "detail": "북문 이용", "sourceDate": "2026-11-21"}
            ctx.route(endpoint, lambda route: route.fulfill(json={
                **fixture, "serverNow": "2026-11-21T14:59:59Z", "bulletins": [tomorrow_information]
            }))
            for open_before_midnight in (False, True):
                midnight = ctx.new_page()
                midnight.clock.install(time=datetime(2026, 11, 21, 14, 59, 59, tzinfo=timezone.utc))
                midnight.goto(origin)
                midnight_button = midnight.locator("#supplies-button")
                expect(midnight_button).to_have_class(re.compile(r"\bhas-items\b"))
                midnight_dialog = midnight.locator("#supplies-dialog")
                if open_before_midnight:
                    midnight_button.tap()
                    expect(midnight_dialog).to_be_visible()
                    expect(midnight.locator("#kidsnote-information-list")).to_contain_text("출입구 임시 변경")
                    midnight.clock.fast_forward(1200)
                else:
                    midnight.clock.set_system_time(datetime(2026, 11, 21, 15, 0, 0, 100000, tzinfo=timezone.utc))
                    midnight_button.evaluate("el => el.click()")
                expect(midnight_button).not_to_have_class(re.compile(r"\bhas-items\b"))
                expect(midnight_dialog).to_be_visible()
                expect(midnight_dialog.get_by_role("status")).to_contain_text("연결 후 확인")
                expect(midnight.locator("#supplies-list li")).to_have_count(0)
                expect(midnight.locator("#kidsnote-information-list li")).to_have_count(0)
                midnight.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("viewport", [(1280, 800), (390, 844)])
def test_future_empty_supply_days_wait_for_review_without_restoring_items(tmp_path, viewport):
    fixture = json.loads((ROOT / "tests/fixtures/supplies-today.json").read_text(encoding="utf-8"))
    sunday = {**fixture, "targetDate": "2026-11-29", "serverNow": "2026-11-28T22:00:00Z",
              "items": [], "state": "NEEDS_REVIEW", "complete": False, "deadlineState": "MISSED",
              "reasonCode": "SOURCE_INCOMPLETE", "weekPreparations": [], "checkedAt": None, "publishedAt": None}
    shell = tmp_path / "web"
    shutil.copytree(ROOT / "web", shell)
    html = shell / "index.html"
    html.write_text(html.read_text(encoding="utf-8").replace(
        '<html ', '<html data-supplies-enabled="true" ', 1), encoding="utf-8")
    server = start_server(shell, store={"items": []}, state_file=tmp_path / "state.json", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    response = {"json": sunday}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]},
                                          has_touch=True, service_workers="allow",
                                          timezone_id="America/Los_Angeles")
            context.route("https://**/*", lambda route: route.abort())
            context.route(origin + "api/supplies/today", lambda route: route.fulfill(json=response["json"]))
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.clock.install(time=datetime(2026, 11, 28, 22, tzinfo=timezone.utc))
            page.goto(origin)
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            page.locator("#supplies-button").tap()
            dialog = page.locator("#supplies-dialog")
            expect(dialog).to_be_visible()
            days = dialog.locator("#week-days > li")
            labels = days.locator(".week-day-status")
            expect(days).to_have_count(5)
            assert days.locator("time").evaluate_all("els => els.map(el => el.dateTime)") == [
                "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
            expect(labels).to_have_text(["준비물 확인 중"] * 5)
            expect(dialog.locator("#supplies-dialog-status")).to_contain_text("확인 필요")
            expect(dialog.locator("#supplies-list li")).to_have_count(0)
            expect(days.locator("strong")).to_have_count(0)

            def refresh(payload):
                response["json"] = payload
                with page.expect_response(origin + "api/supplies/today") as fetched:
                    page.clock.fast_forward(901000)
                fetched.value.finished()
                expect(dialog.locator("#supplies-dialog-status")).to_contain_text({
                    "EMPTY": "준비물 없음", "READY": "오늘 준비물 1개", "PENDING": "갱신 대기",
                    "AUTH_REQUIRED": "키즈노트 재인증 필요", "NEEDS_REVIEW": "확인 필요",
                }[payload["state"]])

            # Complete decisions and ordinary pending/auth states retain their existing empty wording.
            for state, complete, reason in [("EMPTY", True, None), ("READY", True, None),
                                             ("PENDING", False, None), ("AUTH_REQUIRED", False, "SESSION_EXPIRED")]:
                item = {**fixture["items"][0], "applicableDate": sunday["targetDate"]}
                refresh({**sunday, "state": state, "complete": complete, "reasonCode": reason,
                         "checkedAt": "2026-11-28T20:27:00Z" if complete else None,
                         "publishedAt": "2026-11-28T20:29:00Z" if complete else None,
                         "deadlineState": "PENDING" if state == "PENDING" else "MISSED",
                         "items": [item] if state == "READY" else []})
                expect(labels).to_have_text(["등록된 안내 없음"] * 5)

            verified = {"kind": "PREPARATION", "status": "VERIFIED", "date": "2026-11-30",
                        "title": "합성 검증 품목", "detail": "등원할 때 제출", "sourceDate": "2026-11-27"}
            review = {**verified, "status": "REVIEW_REQUIRED", "date": "2026-12-01", "title": "합성 검토 품목"}
            activity = {"date": "2026-12-02", "title": "합성 행사", "audience": "INCLUDES_ONE",
                        "preparations": [{"label": "합성 행사 물품", "dueDate": "2026-12-03"}]}
            other = {**activity, "date": "2026-12-04", "title": "다른 대상 행사", "audience": "OTHER"}
            projection = {**verified, "title": "지난 계획 품목", "detail": "예정 · 당일 재확인 · 수량: 1개"}
            refresh({**sunday, "weekPreparations": [verified, review, projection],
                     "nextMonthlyCalendar": {"month": "2026-12", "status": "AVAILABLE", "events": [activity, other]}})
            expect(days.nth(0)).to_contain_text("합성 검증 품목")
            expect(days.nth(0).locator(".week-day-status")).to_have_count(0)
            expect(days.nth(1).locator(".week-day-status")).to_have_text("준비물 확인 중")
            expect(dialog.locator("#kidsnote-week")).not_to_contain_text("합성 검토 품목")
            expect(dialog.locator("#kidsnote-upcoming-list li strong")).to_have_text(["합성 검증 품목"])
            expect(dialog).not_to_contain_text("지난 계획 품목")
            expect(days.nth(2)).not_to_contain_text("합성 행사")
            expect(days.nth(3)).to_contain_text("합성 행사 물품")
            expect(days.nth(3).locator(".week-day-status")).to_have_count(0)
            expect(days.nth(4)).not_to_contain_text("다른 대상 행사")
            expect(days.nth(4).locator(".week-day-status")).to_have_text("준비물 확인 중")

            routine = ["원복", "운동화", "개인 물병"]
            projected_rows = [{**verified, "title": title} for title in [*routine, "세탁한 이불"]]
            mixed = {**verified, "date": "2026-12-01", "title": "미술 활동 준비",
                     "detail": "준비물: 원복, 미술 앞치마, 운동화, 개인물병"}
            scheduled = {**activity, "preparations": [
                {"label": label, "dueDate": activity["date"]} for label in [*routine, "색연필"]]}
            unconfirmed = {**scheduled, "audience": "UNCONFIRMED", "title": "대상 미정 활동",
                           "preparations": [{"label": "별도 교구", "dueDate": activity["date"]}]}
            refresh({**sunday, "weekPreparations": [*projected_rows, mixed], "nextMonthlyCalendar": {
                "month": "2026-12", "status": "AVAILABLE", "events": [scheduled, unconfirmed]}})
            week = dialog.locator("#kidsnote-week")
            for label in [*routine, "개인물병", "별도 교구"]:
                expect(week).not_to_contain_text(label)
                expect(dialog.locator("#kidsnote-upcoming-list")).not_to_contain_text(label)
            expect(days.nth(0)).to_contain_text("세탁한 이불")
            expect(days.nth(1)).to_contain_text("미술 앞치마")
            expect(days.nth(2)).to_contain_text("색연필")

            # The API removes withdrawn or other-scope rows. Never restore a previously displayed item.
            refresh(sunday)
            expect(labels).to_have_text(["준비물 확인 중"] * 5)
            expect(days.locator("strong")).to_have_count(0)
            expect(dialog.locator("#kidsnote-upcoming-list li")).to_have_count(0)
            expect(dialog).not_to_contain_text("합성 검증 품목")
            expect(dialog).not_to_contain_text("합성 검토 품목")
            older_note = {"kind": "INFORMATION", "status": "VERIFIED", "date": "2026-11-28",
                          "title": "지난 출입구 안내", "detail": "이전 안내", "sourceDate": "2026-11-27"}
            today_note = {**older_note, "date": sunday["targetDate"], "title": "오늘 출입구 안내"}
            undated_note = {**older_note, "date": None, "title": "날짜 미확인 안내", "sourceDate": sunday["targetDate"]}
            next_note = {**older_note, "date": "2026-11-30", "title": "내일 출입구 안내"}
            later_note = {**older_note, "date": "2026-12-02", "title": "다음 달 출입구 안내"}
            excluded = [older_note, today_note, undated_note]
            information = dialog.locator("#kidsnote-information-list")
            button = page.locator("#supplies-button")
            refresh({**sunday, "bulletins": [later_note, *excluded, next_note]})
            expect(information.locator("strong")).to_have_text(["내일 출입구 안내", "다음 달 출입구 안내"])
            expect(button).to_have_class(re.compile(r"\bhas-items\b"))
            refresh({**sunday, "bulletins": excluded})
            expect(information.locator("li")).to_have_count(0)
            expect(information).to_be_hidden()
            expect(button).not_to_have_class(re.compile(r"\bhas-items\b"))
            expect(button).not_to_have_attribute("aria-description", "확인할 일정과 안내가 있습니다.")
            screenshot_dir = os.environ.get("FAMILY_SUPPLIES_SCREENSHOT_DIR")
            if screenshot_dir:
                page.screenshot(path=Path(screenshot_dir) / f"supplies-future-review-{viewport[0]}x{viewport[1]}.png")
            assert dialog.locator(".dialog-body").evaluate("el => el.scrollWidth === el.clientWidth")

            # Use the API's Seoul date, not the device's date; leave past and today's wording alone.
            wednesday = {**sunday, "targetDate": "2026-12-02", "serverNow": "2026-12-01T22:00:00Z"}
            response["json"] = wednesday
            page.clock.set_system_time(datetime(2026, 12, 1, 22, tzinfo=timezone.utc))
            page.reload()
            page.locator("#supplies-button").tap()
            expect(labels).to_have_text(["등록된 안내 없음", "등록된 안내 없음", "확인 필요",
                                        "준비물 확인 중", "준비물 확인 중"])
            assert not errors
            context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_installed_family_profile_updates_without_mixing_shell_files(tmp_path):
    source = ROOT / "web"
    template = re.search(r'^const CACHE_VERSION = "([^"]+)";$', (source / "sw.js").read_text(encoding="utf-8"), re.M)[1]
    for version in ("test-old", "test-next", "test-auto"):
        directory = tmp_path / version
        shutil.copytree(source, directory)
        for file in directory.glob("*"):
            if file.suffix not in {".js", ".css", ".html"}:
                continue
            text = file.read_text(encoding="utf-8").replace(f'="{template}"', f'="{version}"')
            text = text.replace(f'?release={template}', f'?release={version}')
            text = text.replace(f'const CACHE_VERSION = "{template}";', f'const CACHE_VERSION = "{version}";')
            if file.name == "index.html":
                text = text.replace('<html ', '<html data-supplies-enabled="true" ', 1)
            file.write_text(text, encoding="utf-8")
    release = {"directory": "test-old", "fault": False, "auth_expired": False}
    failed_asset = threading.Event()
    fixture = (ROOT / "tests/fixtures/supplies-today.json").read_bytes()
    shell_types = {}

    class ReleaseHandler(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                          ".js": "text/javascript", ".woff2": "font/woff2", ".wav": "audio/wav",
                          ".svg": "image/svg+xml"}

        def __init__(self, *args):
            super().__init__(*args, directory=tmp_path / release["directory"])

        def log_message(self, *args):
            pass

        def send_header(self, keyword, value):
            if keyword.lower() == "content-type":
                shell_types[self.path] = value
            super().send_header(keyword, value)

        def do_GET(self):
            location = urlsplit(self.path)
            if release["auth_expired"] and location.path == "/":
                self.send_response(302)
                self.send_header("Location", "/login")
                self.end_headers()
                return
            if release["fault"] and location.path == "/supplies.js" and location.query == "release=test-next":
                failed_asset.set()
                self.close_connection = True
                return
            if location.path == "/sw.js":
                body = (Path(self.directory) / "sw.js").read_bytes()
                if release.get("login_html") and self.headers.get("Sec-Fetch-Dest") != "serviceworker":
                    body = b"<html>Sign in</html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if location.path == "/api/supplies/today":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(fixture)
                return
            super().do_GET()

    server = DashboardHTTPServer(("127.0.0.1", 0), ReleaseHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(
                str(tmp_path / "s7-profile"), viewport={"width": 1024, "height": 640},
                has_touch=True, timezone_id="Asia/Seoul",
            )
            context.route("https://**/*", lambda route: route.abort())
            page = context.pages[0]
            page.clock.install(time=datetime(2026, 11, 20, 22, tzinfo=timezone.utc))
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(origin)
            try:
                page.wait_for_function("navigator.serviceWorker.controller")
            except Exception as error:
                raise AssertionError(f"Synthetic shell installation: {shell_types}; page errors: {errors}") from error
            expect(page.locator("#supplies-button")).to_be_enabled()
            status = page.locator("#shell-status")

            def open_settings():
                # A fresh navigation can expose the release meta before the editor is wired.
                expect(page.locator("#shell-release")).to_have_text(re.compile(r"가족 보드 · test-(old|next|auto)"))
                page.locator("#parent-lock-btn").focus()
                page.keyboard.down("Space")
                page.clock.fast_forward(3010)
                page.keyboard.up("Space")
                expect(page.locator("#parent-dialog")).to_be_visible()

            open_settings()
            expect(page.locator("#shell-release")).to_have_text("가족 보드 · test-old")
            expect(status).to_have_text("최신 버전")
            context.set_offline(True)
            expect(status).to_contain_text("오프라인")
            release["login_html"] = True
            context.set_offline(False)
            expect(status).to_have_text("확인 불가")
            release["login_html"] = False
            page.get_by_role("button", name="버전 다시 확인").click()
            expect(status).to_have_text("최신 버전")
            page.locator("#btn-close-dialog").click()
            page.evaluate("""async () => {
              const stateKey = 'family_dashboard_state_v1';
              localStorage.setItem(stateKey, JSON.stringify({...JSON.parse(localStorage.getItem(stateKey) || '{}'), childName:'테스트 별명'}));
              const { putMediaItems } = await import('./media_store.js?release=test-old');
              const blob = new Blob([Uint8Array.from(atob('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'), ch=>ch.charCodeAt(0))],
                {type:'image/gif'});
              await putMediaItems([{id:'s7-test-gif', theme:'babyshark', step:'step1', relPath:'test.gif',
                displayName:'test.gif', mimeType:'image/gif', blob}]);
            }""")
            release.update(directory="test-next", fault=True)
            page.evaluate("async () => (await navigator.serviceWorker.ready).update()")
            assert failed_asset.wait(5), "The interrupted deployment did not reach its failed asset"
            page.wait_for_function("""async () => {
              const r = await navigator.serviceWorker.ready;
              return !r.installing && !r.waiting;
            }""")
            page.reload(wait_until="domcontentloaded")
            revision = page.locator('meta[name="family-dashboard-release"]')
            expect(revision).to_have_attribute("content", "test-old")
            expect(page.locator("#supplies-button")).to_be_enabled()
            open_settings()
            expect(status).to_have_text("업데이트 필요")
            page.locator("#btn-close-dialog").click()
            expect(page.locator("#shell-update")).to_be_hidden()
            assert not errors

            release["fault"] = False
            # Keep parent settings open so controllerchange defers auto-reload instead of discarding edits.
            open_settings()
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow'))")
            # A retry on a continuously open board also covers a reconnect during a failed install.
            page.clock.fast_forward(5 * 60 * 1000)
            expect(status).to_have_text("새 버전 준비 완료")
            expect(revision).to_have_attribute("content", "test-old")
            page.locator("#btn-close-dialog").click()
            expect(page.locator("#shell-update")).to_be_visible()
            page.locator("#shell-update").tap()
            expect(revision).to_have_attribute("content", "test-next")
            open_settings()
            expect(status).to_have_text("최신 버전")
            expect(page.locator("#shell-release")).to_have_text("가족 보드 · test-next")
            page.locator("#btn-close-dialog").click()
            expect(page.locator("#supplies-button")).to_be_enabled()
            assert page.evaluate("""async () => {
              const state = JSON.parse(localStorage.getItem('family_dashboard_state_v1'));
              const { loadMediaPoolByTheme } = await import('./media_store.js?release=test-next');
              const pool = await loadMediaPoolByTheme();
              return state.childName==='테스트 별명' &&
                Object.values(pool.babyshark).flat().some(item=>item.id==='s7-test-gif' && item.blob.type==='image/gif');
            }""")
            page.goto(origin + "?open=family&rev=test-next")
            expect(revision).to_have_attribute("content", "test-next")
            expect(page.locator("#supplies-button")).to_be_enabled()
            # When no dialog is open, controllerchange auto-reloads straight into the newer shell without a manual tap.
            release.update(directory="test-auto", fault=False)
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow'))")
            expect(revision).to_have_attribute("content", "test-auto")
            open_settings()
            expect(status).to_have_text("최신 버전")
            expect(page.locator("#shell-release")).to_have_text("가족 보드 · test-auto")
            page.locator("#btn-close-dialog").click()
            context.set_offline(True)
            page.goto(origin, wait_until="domcontentloaded")
            expect(revision).to_have_attribute("content", "test-auto")
            expect(page.locator("#clock-face")).to_be_visible()
            expect(page.locator("#supplies-button")).not_to_have_class(re.compile(r"\bhas-items\b"))
            page.locator("#supplies-button").tap()
            expect(page.locator("#supplies-dialog-status")).to_contain_text("연결 후 확인")
            page.keyboard.press("Escape")
            context.set_offline(False)
            release["auth_expired"] = True
            page.goto(origin, wait_until="domcontentloaded")
            expect(page).to_have_url(origin + "login")
            assert not errors
            context.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

def test_weather_partial_forecast_and_older_cache(tmp_path):
    server = start_server(ROOT / "web", store={"items": []}, state_file=tmp_path / "state.json", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1024, "height": 640}, timezone_id="UTC")
            ctx.route("https://**/*", lambda route: route.abort())
            ctx.route("https://api.open-meteo.com/**", lambda route: route.fulfill(json={
                "current": {"time": "2026-11-21T07:00", "temperature_2m": 7, "weather_code": 42},
                "daily": {"time": ["2026-11-22", "2026-11-21"], "weather_code": [42, 3],
                          "temperature_2m_min": [-8, 2], "temperature_2m_max": [None, 6]},
                "hourly": {"time": ["2026-11-22T09:00", "2026-11-21T16:00"],
                           "temperature_2m": [77, 4], "apparent_temperature": [70, 0],
                           "precipitation_probability": [90, 101]},
            }))
            page = ctx.new_page()
            page.clock.install(time=datetime(2026, 11, 20, 22, 5, tzinfo=timezone.utc))
            page.goto(url)
            expect(page.locator("#date-pill")).to_have_attribute("datetime", "2026-11-21")
            expect(page.locator("#weather-temp")).to_have_text("7°")
            expect(page.locator("#weather-cond")).to_have_text("현재 날씨 미확인")
            expect(page.locator("#weather-range")).to_have_text("최저 2° · 최고 6°")
            expect(page.locator("#tomorrow-low")).to_have_text("-8°")
            expect(page.locator("#tomorrow-high")).to_have_text("—")
            expect(page.locator("#tomorrow-condition")).to_have_text("날씨 미확인")
            expect(page.locator("#hourly-strip strong").first).to_have_text("—")
            expect(page.locator("#commute-09")).to_have_text("등원 체감 미확인 미확인")
            expect(page.locator("#commute-16")).to_have_text("하원 체감 0°C 미확인")
            expect(page.locator("#air-grade")).to_have_text("확인 불가")

            ctx.unroute("https://api.open-meteo.com/**")
            page.reload()
            expect(page.locator("#weather-source")).to_have_text("저장된 예보")
            expect(page.locator("#weather-source")).to_be_visible()
            expect(page.locator("#tomorrow-low")).to_have_text("-8°")
            expect(page.locator("#commute-16 [data-feels]")).to_have_text("0°C")
            page.clock.fast_forward(3 * 60 * 60 * 1000 + 1000)
            expect(page.locator("#tomorrow-range")).to_be_hidden()
            expect(page.locator("#weather-temp")).to_be_hidden()
            expect(page.locator("#commute-16 [data-feels]")).to_have_text("미확인")
            expect(page.locator("#tomorrow-condition")).to_have_text("예보 확인 불가")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
