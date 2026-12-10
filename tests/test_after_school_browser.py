"""Child and parent interaction on the production dashboard with synthetic weather only."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import threading
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
AFTER = ["shoes_away", "outerwear_away", "bag_away", "wash_hands"]
NOW = datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc)  # D19:30 KST; representative is T19:00.
WEATHER_KEY = "family_dashboard_weather_cache_v2"
AIR_KEY = "family_dashboard_air_forecast_v1"
TTL_MS = 10_800_000


def weather_payloads():
    """D, T and D+2 deliberately differ in every forecast family."""
    times = [f"2026-12-{day:02d}T{hour:02d}:00" for day in (4, 5, 6) for hour in range(24)]
    temperatures = [10 + h for h in range(24)] + [2] * 24 + [60 + h for h in range(24)]
    for hour, value in {0: -3, 9: 0, 12: 4, 15: 9, 18: 3, 19: 7, 20: 8, 23: -1}.items():
        temperatures[24 + hour] = value
    feels = [20 + h for h in range(24)] + [1] * 24 + [70 + h for h in range(24)]
    rain = [10] * 24 + [30] * 24 + [99] * 24
    feels[24 + 9], feels[24 + 16] = 0, -4
    rain[24 + 9], rain[24 + 16] = 0, 70
    weather = {
        "timezone": "Asia/Seoul",
        "current_units": {"temperature_2m": "°C"},
        "current": {"time": "2026-12-04T19:30", "temperature_2m": 5, "weather_code": 0},
        "daily_units": {"temperature_2m_min": "°C", "temperature_2m_max": "°C", "weather_code": "wmo code"},
        "daily": {"time": ["2026-12-04", "2026-12-05", "2026-12-06"],
                  "temperature_2m_min": [1, -2, 60], "temperature_2m_max": [33, 9, 90],
                  "weather_code": [0, 71, 95]},
        "hourly_units": {"temperature_2m": "°C", "apparent_temperature": "°C",
                         "precipitation_probability": "%", "weather_code": "wmo code"},
        "hourly": {"time": times, "temperature_2m": temperatures, "apparent_temperature": feels,
                   "precipitation_probability": rain, "weather_code": [0] * 24 + [61] * 24 + [95] * 24},
    }
    air = {
        "timezone": "Asia/Seoul",
        "current": {"time": "2026-12-04T19:30", "pm10": 12, "pm2_5": 5},
        "hourly_units": {"pm10": "μg/m³", "pm2_5": "μg/m³"},
        "hourly": {"time": times, "pm10": [12] * 24 + [90] * 24 + [200] * 24,
                   "pm2_5": [5] * 24 + [20] * 24 + [100] * 24},
    }
    return weather, air


WEATHER, AIR = weather_payloads()


@pytest.fixture(scope="module")
def browser_and_url():
    class BrowserFixtureServer(ThreadingHTTPServer):
        request_queue_size = 64

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    server = BrowserFixtureServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT / "web")))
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


def open_weather_page(browser_and_url, size, *, weather=None, air=None, now=NOW, timezone_id="Asia/Seoul",
                      reduced_motion="reduce", has_touch=False):
    browser, url = browser_and_url
    context = browser.new_context(viewport={"width": size[0], "height": size[1]}, timezone_id=timezone_id,
                                  reduced_motion=reduced_motion, has_touch=has_touch, service_workers="block")
    page = context.new_page()
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**/*", lambda route: route.abort())
    page.route("https://api.open-meteo.com/**", lambda route: route.fulfill(json=WEATHER if weather is None else weather))
    page.route("https://air-quality-api.open-meteo.com/**", lambda route: route.fulfill(json=AIR if air is None else air))
    page.route("**/api/health", lambda route: route.fulfill(status=404))
    page.clock.install(time=now)
    page.clock.pause_at(now)
    return context, page, url, errors


def test_after_school_play_touches_restore_and_roll_over(browser_and_url):
    context, page, url, errors = open_weather_page(
        browser_and_url, (1280, 800), reduced_motion="no-preference", has_touch=True)
    page.add_init_script("""(() => {
      window.playNotes = [];
      window.wordVoicePlays = [];
      const startClip = AudioBufferSourceNode.prototype.start;
      const stopClip = AudioBufferSourceNode.prototype.stop;
      AudioBufferSourceNode.prototype.start = function (when, offset, duration) {
        if (this.buffer?.duration > 15) {
          this.wordVoicePlay = {offset, duration, stopped: false};
          window.wordVoicePlays.push(this.wordVoicePlay);
        }
        return startClip.apply(this, arguments);
      };
      AudioBufferSourceNode.prototype.stop = function () {
        if (this.wordVoicePlay) this.wordVoicePlay.stopped = true;
        return stopClip.apply(this, arguments);
      };
      const create = AudioContext.prototype.createOscillator;
      AudioContext.prototype.createOscillator = function () {
        const tone = create.call(this);
        const start = tone.start.bind(tone);
        const stop = tone.stop.bind(tone);
        let cue;
        tone.start = when => {
          cue = { note: tone.frequency.value, when };
          window.playNotes.push(cue);
          start(when);
        };
        tone.stop = when => {
          if (Number.isFinite(when)) cue.end = when;
          return stop(when);
        };
        return tone;
      };
    })()""")
    shell = page.locator("#dashboard-shell")
    panel = page.locator("#after-school-play")
    short = panel.locator(".play-number").first
    long = panel.locator(".play-number").last
    word = panel.locator(".play-word").first
    parent = page.locator("#parent-dialog")

    def switch(mode):
        open_settings(page)
        parent.get_by_role("tab", name=mode, exact=True).click()
        parent.locator("#btn-open-routine").click()
        expect(parent).to_be_hidden()
        page.clock.fast_forward(350)

    def take_notes(number):
        page.wait_for_function("n => window.playNotes.length === n", arg=number)
        return page.evaluate("window.playNotes.splice(0)")

    try:
        page.goto(url)
        expect(panel).to_be_hidden()
        switch("하원")
        expect(shell).to_have_attribute("data-routine-id", "after_school")
        short_goal = int(short.get_attribute("data-goal"))
        long_goal = int(long.get_attribute("data-goal"))
        assert 1 <= short_goal <= 5 < long_goal <= 10
        count_shapes = panel.locator(".play-dots")
        today_shape = count_shapes.first.get_attribute("data-shape")
        assert today_shape in {"circle", "triangle", "square", "star", "heart", "diamond"}
        expect(count_shapes.last).to_have_attribute("data-shape", today_shape)
        expect(long.locator("svg.play-dot path")).to_have_count(long_goal)
        expect(panel.locator(".play-theme")).to_have_count(0)
        original_words = panel.locator(".play-word-name").all_text_contents()
        assert len(set(original_words)) == 4
        notes = []
        for count in range(1, long_goal):
            long.tap()
            expect(long.locator("[data-filled]")).to_have_count(count)
            notes.append(take_notes(1)[0]["note"])
        assert notes == sorted(set(notes))
        expect(short).to_have_attribute("data-count", "0")
        long.tap()
        expect(long).to_have_attribute("data-complete", "")
        expect(long.get_by_text("다시 세기", exact=False)).to_have_count(0)
        win = take_notes(4)
        assert win[0]["note"] > notes[-1]
        assert 0.4 <= win[-1]["end"] - win[0]["when"] <= 0.5
        assert long.locator(".play-numeral").evaluate(
            "(el) => getComputedStyle(el).animationName") == "play-prize"
        screenshot(page, "play-landscape-count-complete")

        page.reload()
        expect(long).to_have_attribute("data-count", str(long_goal))
        expect(count_shapes.first).to_have_attribute("data-shape", today_shape)
        assert panel.locator(".play-word-name").all_text_contents() == original_words
        assert page.evaluate("window.playNotes") == []
        long.tap()
        expect(long).to_have_attribute("data-count", str(long_goal))
        box = long.bounding_box()
        touch = [{"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}]
        cdp = context.new_cdp_session(page)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": touch})
        page.clock.fast_forward(999)
        expect(long).to_have_attribute("data-count", str(long_goal))
        page.clock.fast_forward(1)
        expect(long).to_have_attribute("data-count", "0")
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        expect(long).to_have_attribute("data-count", "0")
        expect(panel.get_by_text("다시 세기", exact=False)).to_have_count(0)
        reset = take_notes(2)
        assert reset[0]["note"] > reset[1]["note"]

        word.tap()
        expect(word).to_have_class(re.compile("play-word-touched"))
        assert word.locator(".play-picture").evaluate(
            "(el) => getComputedStyle(el).animationName") == "play-word-wiggle"
        assert word.locator(".play-sparkle").evaluate(
            "(el) => getComputedStyle(el).animationName") == "play-word-sparkle"
        assert take_notes(2)[0]["note"] != reset[0]["note"]
        page.wait_for_function("window.wordVoicePlays.length === 1")
        expected_range = page.evaluate("""async word => {
            const {WORD_VOICE, WORD_VOICE_RATE} = await import('./word-voice.js?release=v41');
            return WORD_VOICE[word].map(samples => samples / WORD_VOICE_RATE);
        }""", original_words[0])
        first_voice = page.evaluate("window.wordVoicePlays[0]")
        assert [first_voice["offset"], first_voice["duration"]] == expected_range
        word.tap()
        take_notes(2)
        page.wait_for_function("window.wordVoicePlays.length === 2 && window.wordVoicePlays[0].stopped")
        short.tap()
        expect(short).to_have_attribute("data-count", "1")
        take_notes(4 if short_goal == 1 else 1)

        switch("등원")
        expect(panel).to_be_hidden()
        switch("하원")
        expect(short).to_have_attribute("data-count", "1")
        page.evaluate("""() => {
          const put = IDBObjectStore.prototype.put;
          window.restorePlayStore = () => { IDBObjectStore.prototype.put = put; };
          IDBObjectStore.prototype.put = function (value, key) {
            if (String(key).startsWith('after-school-play:')) throw Error('test storage failure');
            return put.call(this, value, key);
          };
        }""")
        long.tap()
        expect(long.get_by_text("다시 눌러요")).to_be_visible()
        expect(long).to_have_attribute("data-count", "0")
        assert page.evaluate("window.playNotes") == []
        page.evaluate("window.restorePlayStore()")
        open_settings(page)
        expect(parent.locator("#chk-sound")).to_be_checked()
        parent.locator("#chk-sound").uncheck()
        parent.locator("#btn-save-close").click()
        expect(parent).to_be_hidden()
        page.emulate_media(reduced_motion="reduce")
        word.tap()
        assert word.locator(".play-picture").evaluate(
            "(el) => getComputedStyle(el).animationName") == "none"
        assert page.evaluate("window.playNotes") == []
        assert page.evaluate("window.wordVoicePlays.length") == 2

        page.clock.fast_forward(4.5 * 60 * 60 * 1000 + 1000)
        page.wait_for_function("""words => JSON.stringify([...document.querySelectorAll(".play-word-name")]
            .map(el => el.textContent)) !== JSON.stringify(words)""", arg=original_words)
        expect(short).to_have_attribute("data-count", "0")
        expect(long).to_have_attribute("data-count", "0")
        expect(count_shapes.first).not_to_have_attribute("data-shape", today_shape)
        shapes = {today_shape}
        previous = count_shapes.first.get_attribute("data-shape")
        shapes.add(previous)
        for _ in range(9):
            page.clock.fast_forward(86_400_000)
            expect(count_shapes.first).not_to_have_attribute("data-shape", previous)
            previous = count_shapes.first.get_attribute("data-shape")
            expect(count_shapes.last).to_have_attribute("data-shape", previous)
            shapes.add(previous)
        assert shapes == {"circle", "triangle", "square", "star", "heart", "diamond"}
        assert errors == []
    finally:
        context.close()


@pytest.mark.parametrize("size", [(360, 800), (581, 960)])
def test_narrow_play_rows_are_visible_and_reachable(browser_and_url, size):
    context, page, url, errors = open_weather_page(browser_and_url, size, has_touch=True)
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        cards = page.locator("#after-school-play button")
        expect(cards).to_have_count(6)
        assert cards.evaluate_all("""controls => controls.every(control => {
          const {left,right,top,bottom,width,height} = control.getBoundingClientRect();
          const center = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
          return width >= 44 && height >= 44 && top >= 0 && bottom <= innerHeight
            && center?.closest("button") === control;
        })""")
        number = page.locator(".play-number").last
        number.tap()
        expect(number).to_have_attribute("data-count", "1")
        page.locator(".play-word").first.tap()
        expect(page.locator(".play-word").first).to_have_class(re.compile("play-word-touched"))
        assert errors == []
    finally:
        context.close()


@pytest.mark.parametrize("size", [(360, 800), (800, 1280), (1280, 800)])
def test_hangeul_curriculum_cards_show_full_words_and_matching_pictures(browser_and_url, size):
    now = datetime(2026, 12, 7, 9, tzinfo=timezone.utc)
    context, page, url, errors = open_weather_page(browser_and_url, size, now=now, has_touch=True)
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        deck = page.locator(".play-word-list")
        cards = deck.get_by_role("button")
        labels = deck.locator(".play-word-name")
        expect(labels).to_have_text(["치약", "칫솔", "휴지", "수건"])
        expect(deck.locator(".play-picture-art")).to_have_count(2)
        page.reload()
        expect(labels).to_have_text(["치약", "칫솔", "휴지", "수건"])

        page.clock.fast_forward(86_400_000)
        expect(labels).to_have_text(["개구리", "원숭이", "얼룩말", "타조"])
        expect(deck.locator(".play-picture")).to_have_count(4)
        expect(deck.locator(".play-picture-art")).to_have_count(1)
        cards.last.tap()
        expect(cards.last).to_have_class(re.compile("play-word-touched"))

        page.clock.fast_forward(86_400_000)
        expect(labels).to_have_text(["주스", "빵", "사탕", "아이스크림"])
        expect(deck.get_by_role("button", name="아이스크림", exact=True)).to_be_visible()
        assert cards.evaluate_all("""buttons => buttons.every(button => {
          const bounds = button.getBoundingClientRect();
          const range = document.createRange();
          range.selectNodeContents(button.querySelector(".play-word-name"));
          return [...range.getClientRects()].every(rect => rect.left >= bounds.left &&
            rect.right <= bounds.right && rect.top >= bounds.top && rect.bottom <= bounds.bottom);
        })""")
        assert page.locator(".play-dots").evaluate_all("""groups => groups.every(group => {
          const shift = parseFloat(getComputedStyle(group).translate);
          const number = group.previousElementSibling.getBoundingClientRect();
          const shapes = group.getBoundingClientRect();
          return shift <= -2 && shift >= -6 && shapes.left >= number.right;
        })""")
        assert errors == []
    finally:
        context.close()


def switch_routine(page, label, routine_id):
    open_settings(page)
    parent = page.locator("#parent-dialog")
    parent.get_by_role("tab", name=label, exact=True).click()
    parent.locator("#btn-open-routine").click()
    expect(parent).to_be_hidden()
    expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", routine_id)


def assert_shared_weather(page):
    zone = page.locator(".weather-zone")
    expect(zone).to_have_count(1)
    expect(page.locator("#after-school-weather, [data-forecast-date], [data-forecast-hour]")).to_have_count(0)
    for selector in ("#date-pill", "#weather-emoji", "#weather-temp", "#weather-cond", "#weather-range",
                     "#weather-source", "#hourly-strip", "#tomorrow-icon", "#tomorrow-low", "#tomorrow-high",
                     "#commute-09", "#commute-16", "#air-badge"):
        expect(zone.locator(selector)).to_have_count(1)
    for name in ("시간별 기온", "내일", "등원", "하원"):
        expect(zone.get_by_role("region", name=name, exact=True)).to_be_visible()
    expect(zone.locator(".commute-rain svg[aria-label='강수확률']")).to_have_count(2)
    expect(page.locator("#hourly-strip .hourly-cell > span")).to_have_text(["9시", "12시", "15시", "18시"])
    return zone


def assert_complete_forecast(page, after):
    zone = assert_shared_weather(page)
    expect(page.locator("#date-pill")).to_have_attribute("datetime", "2026-12-05" if after else "2026-12-04")
    expect(page.locator("#date-pill")).to_have_text("2026년 12월 5일 토요일" if after else "2026년 12월 4일 금요일")
    expect(page.locator("#weather-temp")).to_be_visible()
    expect(page.locator("#weather-temp")).to_have_text("7°" if after else "5°")
    expect(page.locator("#weather-emoji")).to_be_visible()
    expect(page.locator("#weather-emoji")).to_have_text("🌧️" if after else "☀️")
    expect(page.locator("#weather-cond")).to_have_text("비" if after else "맑음")
    expect(page.locator("#weather-range")).to_have_text("최저 -2° · 최고 9°" if after else "최저 1° · 최고 33°")
    expect(page.locator("#hourly-strip strong")).to_have_text(["0°", "4°", "9°", "3°"] if after else ["19°", "22°", "25°", "28°"])
    expect(page.locator("#tomorrow-title")).to_have_text("내일")
    expect(page.locator("#tomorrow-date")).to_have_attribute("datetime", "2026-12-05")
    expect(page.locator("#tomorrow-date")).to_have_text("12. 5. (토)")
    expect(page.locator("#tomorrow-icon")).to_be_visible()
    expect(page.locator("#tomorrow-icon")).to_have_text("❄️")
    expect(page.locator("#tomorrow-condition")).to_have_text("눈")
    expect(page.locator("#tomorrow-range dt")).to_have_text(["최저", "최고"])
    expect(page.locator("#tomorrow-range dd")).to_have_text(["-2°", "9°"])
    expect(page.locator("#commute-09 [data-feels]")).to_have_text("0°C" if after else "29°C")
    expect(page.locator("#commute-16 [data-feels]")).to_have_text("-4°C" if after else "36°C")
    expect(page.locator("#commute-09 [data-rain]")).to_have_text("0%" if after else "10%")
    expect(page.locator("#commute-16 [data-rain]")).to_have_text("70%" if after else "10%")
    expect(page.locator("#air-grade")).to_have_text("나쁨" if after else "좋음")
    expect(page.locator("#air-pm25")).to_have_text("초미세 20" if after else "초미세 5")
    expect(page.locator("#air-badge")).to_have_class("air-badge bad" if after else "air-badge good")
    expect(zone).to_have_attribute("aria-label", "서울 내일 날씨" if after else "오늘과 내일 날씨")
    if after:
        description = zone.get_attribute("aria-description")
        assert description and "서울" in description and "Open-Meteo" in description and "19시" in description
        assert "조회" in description and "KST" in description and "09시" in description and "16시" in description
        expect(zone).to_have_attribute("title", description)


@pytest.mark.parametrize("theme", ["babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot"])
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
        assert_complete_forecast(page, True)
        assert cards.evaluate_all("(items) => items.map(item => item.dataset.stepId)") == AFTER
        boxes = [card.bounding_box() for card in cards.all()]
        assert all(box and box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size[0] + 1
                   and box["y"] + box["height"] <= size[1] + 1 for box in boxes)
        assert len({round(box["x"], -1) for box in boxes}) == (4 if size[0] > size[1] else 2)
        header = page.locator(".header-band").bounding_box()
        play = page.locator("#after-school-play").bounding_box()
        assert 0 <= play["y"] - (header["y"] + header["height"]) <= 20
        assert 0 <= boxes[0]["y"] - (play["y"] + play["height"]) <= 20
        assert play["height"] <= 115
        expect(page.locator("#after-school-play button")).to_have_count(6)
        assert page.locator(".play-number").evaluate_all("""cards => cards.every(card => {
          const outer = card.getBoundingClientRect();
          const digit = card.querySelector(".play-numeral").getBoundingClientRect();
          const dots = card.querySelector(".play-dots").getBoundingClientRect();
          const digitCenter = (digit.left + digit.width / 2 - outer.left) / outer.width;
          const y = Math.abs(digit.y + digit.height / 2 - outer.y - outer.height / 2);
          const dotY = Math.abs(dots.y + dots.height / 2 - outer.y - outer.height / 2);
          return digit.left >= outer.left && digitCenter < 0.3 && digit.right < dots.left
            && dots.right <= outer.right && y <= 1 && dotY <= 1;
        })""")
        assert page.locator(".play-word-name").evaluate_all("""words => words.every(word => {
          const style = getComputedStyle(word);
          return style.fontFamily.startsWith('"Pretendard Offline"') && parseFloat(style.fontSize) >= 17;
        })""")
        expect(cards.locator(".step-title")).to_have_count(0)
        assert cards.first.get_by_role("button").bounding_box()["height"] == 52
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
        assert_complete_forecast(page, False)
        expect(page.locator('#cards-grid [aria-current="step"]')).to_have_attribute("data-step-id", "step1")
        assert not errors, errors
    finally:
        context.close()


def weather_geometry(page, root):
    """Measure the shared, visible native weather structure in either mode."""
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
    native = zone.locator(":scope > .weather-main-row, :scope > .weather-footer")
    try:
        page.goto(url)
        expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
        expect(page.locator("meta[name='family-dashboard-release']")).to_have_attribute("content", "v41")
        assert_complete_forecast(page, False)
        expect(native).to_have_count(2)
        for element in native.all():
            expect(element).to_be_visible()
        await_fonts = "async () => {await document.fonts.load('400 16px \"Pretendard Offline\"');await document.fonts.ready;}"
        page.evaluate(await_fonts)
        morning, morning_line = weather_geometry(page, zone)
        original_label = zone.get_attribute("aria-label")
        morning_text = [element.inner_text() for element in native.all()]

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

        assert_geometry(morning, morning_line)
        # Record node identity and semantic structure, not only matching text/geometry.
        schema = page.evaluate("""() => {
          const zone=document.querySelector('.weather-zone');
          window.weatherNodes=[zone,...zone.querySelectorAll('*')];
          return weatherNodes.map(e=>[e.tagName,e.id,e.getAttribute('aria-labelledby')]);
        }""")
        switch_routine(page, "하원", "after_school")
        assert_complete_forecast(page, True)
        assert page.evaluate("""() => {
          const nodes=[document.querySelector('.weather-zone'),...document.querySelectorAll('.weather-zone *')];
          return nodes.every((e,i)=>e===weatherNodes[i]) && nodes.length===weatherNodes.length;
        }""")
        assert page.evaluate("() => weatherNodes.map(e=>[e.tagName,e.id,e.getAttribute('aria-labelledby')])") == schema
        after, after_line = weather_geometry(page, zone)
        assert_geometry(after, after_line)

        page.reload()
        expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "after_school")
        assert_complete_forecast(page, True)
        page.evaluate(await_fonts)
        restored_after, restored_line = weather_geometry(page, zone)
        assert_geometry(restored_after, restored_line)
        switch_routine(page, "등원", "morning")
        assert_complete_forecast(page, False)
        expect(zone).to_have_attribute("aria-label", original_label)
        for element in native.all():
            expect(element).to_be_visible()
        assert [element.inner_text() for element in native.all()] == morning_text
        restored, restored_line = weather_geometry(page, zone)
        assert_geometry(restored, restored_line)
        for _ in range(2):
            switch_routine(page, "하원", "after_school")
            assert_complete_forecast(page, True)
            switch_routine(page, "등원", "morning")
            assert_complete_forecast(page, False)
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("timezone_id", ["Asia/Seoul", "America/Los_Angeles"])
def test_representative_uses_seoul_floor_hour_and_hour_change(browser_and_url, timezone_id):
    context, page, url, errors = open_weather_page(browser_and_url, (1280, 800), timezone_id=timezone_id)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        assert_complete_forecast(page, True)
        page.clock.set_fixed_time(datetime(2026, 12, 4, 11, 0, tzinfo=timezone.utc))
        page.clock.run_for(1001)
        expect(page.locator("#weather-temp")).to_have_text("8°")
        expect(page.locator(".weather-zone")).to_have_attribute("aria-description", re.compile("20시"))
        expect(page.locator("#tomorrow-date")).to_have_attribute("datetime", "2026-12-05")
        forecast = next(parse_qs(urlparse(url).query) for url in requests if "api.open-meteo.com/" in url)
        air = next(parse_qs(urlparse(url).query) for url in requests if "air-quality-api.open-meteo.com/" in url)
        assert set(forecast["hourly"][0].split(",")) >= {"temperature_2m", "weather_code", "apparent_temperature", "precipitation_probability"}
        assert set(air["hourly"][0].split(",")) >= {"pm10", "pm2_5"}
        assert forecast["timezone"] == air["timezone"] == ["Asia/Seoul"]
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("pm25,pm10,grade,cls", [
    (0, 0, "좋음", "good"), (15, 30, "좋음", "good"),
    (16, 30, "보통", "moderate"), (15, 31, "보통", "moderate"), (35, 80, "보통", "moderate"),
    (36, 80, "나쁨", "bad"), (35, 81, "나쁨", "bad"), (75, 150, "나쁨", "bad"),
    (76, 150, "매우나쁨", "very-bad"), (75, 151, "매우나쁨", "very-bad"),
    (None, 20, "확인 불가", ""), (20, None, "확인 불가", ""), (-1, 20, "확인 불가", ""),
])
def test_tomorrow_air_grade_checks_both_particle_sizes(browser_and_url, pm25, pm10, grade, cls):
    air = deepcopy(AIR)
    index = air["hourly"]["time"].index("2026-12-05T19:00")
    air["hourly"]["pm2_5"][index], air["hourly"]["pm10"][index] = pm25, pm10
    context, page, url, errors = open_weather_page(browser_and_url, (800, 1280), air=air)
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        expect(page.locator("#air-grade")).to_have_text(grade)
        assert page.locator("#air-badge").evaluate("el => [...el.classList]") == ["air-badge"] + ([cls] if cls else [])
        if pm25 is not None and pm25 >= 0:
            expect(page.locator("#air-pm25")).to_have_text(f"초미세 {pm25}")
        else:
            expect(page.locator("#air-pm25")).to_be_hidden()
        expect(page.locator("#weather-temp")).to_have_text("7°")
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("missing_day", [False, True], ids=["partial-zero-invalid", "no-tomorrow-no-substitute"])
def test_partial_and_missing_tomorrow_never_borrow_today_or_day_after(browser_and_url, missing_day):
    weather, air = deepcopy(WEATHER), deepcopy(AIR)
    if missing_day:
        for payload, group in ((weather, "daily"), (weather, "hourly"), (air, "hourly")):
            rows = payload[group]
            keep = [i for i, time in enumerate(rows["time"]) if not time.startswith("2026-12-05")]
            payload[group] = {key: [values[i] for i in keep] for key, values in rows.items()}
    else:
        rows = weather["hourly"]
        for field in ("temperature_2m", "weather_code"):
            rows[field][rows["time"].index("2026-12-05T19:00")] = None
        # A nearby half-hour is deliberately not an exact 12:00 forecast.
        rows["time"][rows["time"].index("2026-12-05T12:00")] = "2026-12-05T12:30"
        rows["precipitation_probability"][rows["time"].index("2026-12-05T09:00")] = 101
        rows["apparent_temperature"][rows["time"].index("2026-12-05T16:00")] = "12"
        rows["precipitation_probability"][rows["time"].index("2026-12-05T16:00")] = None
        weather["daily"]["weather_code"][1] = 999
        weather["daily"]["temperature_2m_min"][1], weather["daily"]["temperature_2m_max"][1] = 12, 4
        air["hourly"]["pm2_5"][air["hourly"]["time"].index("2026-12-05T19:00")] = None
    context, page, url, errors = open_weather_page(browser_and_url, (800, 1280), weather=weather, air=air)
    try:
        page.goto(url)
        expect(page.locator("#weather-temp")).to_have_text("5°")
        switch_routine(page, "하원", "after_school")
        assert_shared_weather(page)
        expect(page.locator("#date-pill")).to_have_attribute("datetime", "2026-12-05")
        expect(page.locator("#weather-cond")).to_have_text("날씨 미확인")
        for selector in ("#weather-temp", "#weather-emoji", "#weather-range", "#tomorrow-icon", "#tomorrow-range", "#air-pm25"):
            expect(page.locator(selector)).to_be_hidden()
        expect(page.locator("#hourly-strip strong")).to_have_text(["—"] * 4 if missing_day else ["0°", "—", "9°", "3°"])
        expect(page.locator("#commute-09 [data-feels]")).to_have_text("미확인" if missing_day else "0°C")
        expect(page.locator("#commute-16 [data-feels]")).to_have_text("미확인")
        expect(page.locator(".commute-forecast [data-rain]")).to_have_text(["미확인", "미확인"])
        expect(page.locator("#air-grade")).to_have_text("확인 불가")
        expect(page.locator("#tomorrow-date")).to_have_attribute("datetime", "2026-12-05")
        switch_routine(page, "등원", "morning")
        expect(page.locator("#weather-temp")).to_have_text("5°")
        expect(page.locator("#weather-cond")).to_have_text("맑음")
        assert not errors, errors
    finally:
        context.close()


def block_weather(page):
    page.route("https://api.open-meteo.com/**", lambda route: route.abort())
    page.route("https://air-quality-api.open-meteo.com/**", lambda route: route.abort())


def test_offline_saved_forecast_and_three_hour_expiry(browser_and_url):
    context, page, url, errors = open_weather_page(browser_and_url, (1280, 800))
    try:
        page.goto(url)
        assert_complete_forecast(page, False)
        switch_routine(page, "하원", "after_school")
        assert_complete_forecast(page, True)
        block_weather(page)
        page.reload()
        assert_complete_forecast(page, True)
        expect(page.locator("#weather-source")).to_be_visible()
        expect(page.locator("#weather-source")).to_have_text("저장된 예보")
        description = page.locator(".weather-zone").get_attribute("aria-description")
        assert description.count("저장된 예보") == 2
        assert "날씨" in description and "미세먼지" in description
        page.clock.set_fixed_time(datetime(2026, 12, 4, 13, 31, tzinfo=timezone.utc))
        page.clock.run_for(1001)
        expect(page.locator("#weather-temp")).to_be_hidden()
        expect(page.locator("#weather-cond")).to_have_text("날씨 미확인")
        expect(page.locator("#hourly-strip strong")).to_have_text(["—"] * 4)
        expect(page.locator(".commute-forecast [data-feels], .commute-forecast [data-rain]")).to_have_text(["미확인"] * 4)
        expect(page.locator("#air-grade")).to_have_text("확인 불가")
        expect(page.locator("#tomorrow-icon")).to_be_hidden()
        expect(page.locator("#tomorrow-range")).to_be_hidden()
        switch_routine(page, "등원", "morning")
        expect(page.locator("#weather-cond")).to_have_text("현재 날씨 미확인")
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("key", [WEATHER_KEY, AIR_KEY], ids=["forecast", "air"])
@pytest.mark.parametrize("invalid", ["expired", "wrong-location", "wrong-date", "future"])
def test_saved_forecast_and_air_validate_date_location_and_ttl_independently(browser_and_url, key, invalid):
    context, page, url, errors = open_weather_page(browser_and_url, (1280, 800))
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        assert_complete_forecast(page, True)
        page.evaluate("""({key,invalid,ttl}) => {
          const row=JSON.parse(localStorage.getItem(key));
          const timestamp=row.tomorrow ? 'tomorrowFetchedAt' : 'fetchedAt';
          if(invalid==='expired') row[timestamp]=Date.now()-ttl-1;
          if(invalid==='future') row[timestamp]=Date.now()+60000;
          if(invalid==='wrong-location') row.locationId='elsewhere';
          if(invalid==='wrong-date') {
            if(row.tomorrow) row.tomorrow.date='2026-12-06';else row.date='2026-12-06';
          }
          localStorage.setItem(key,JSON.stringify(row));
        }""", {"key": key, "invalid": invalid, "ttl": TTL_MS})
        block_weather(page)
        page.reload()
        assert_shared_weather(page)
        if key == WEATHER_KEY:
            expect(page.locator("#weather-cond")).to_have_text("날씨 미확인")
            expect(page.locator("#weather-temp")).to_be_hidden()
            expect(page.locator("#hourly-strip strong")).to_have_text(["—"] * 4)
            expect(page.locator("#air-grade")).to_have_text("나쁨")
            expect(page.locator("#air-pm25")).to_have_text("초미세 20")
        else:
            expect(page.locator("#weather-temp")).to_have_text("7°")
            expect(page.locator("#weather-cond")).to_have_text("비")
            expect(page.locator("#air-grade")).to_have_text("확인 불가")
            expect(page.locator("#air-pm25")).to_be_hidden()
        assert not errors, errors
    finally:
        context.close()


def test_legacy_daily_cache_does_not_invent_hourly_commute_or_air(browser_and_url):
    context, page, url, errors = open_weather_page(browser_and_url, (1280, 800))
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        assert_complete_forecast(page, True)
        page.evaluate("""({weather,air}) => {
          const row=JSON.parse(localStorage.getItem(weather));
          row.tomorrow={date:'2026-12-05',min:0,max:9,code:71};
          localStorage.setItem(weather,JSON.stringify(row));localStorage.removeItem(air);
        }""", {"weather": WEATHER_KEY, "air": AIR_KEY})
        block_weather(page)
        page.reload()
        expect(page.locator("#weather-temp")).to_be_hidden()
        expect(page.locator("#weather-cond")).to_have_text("날씨 미확인")
        expect(page.locator("#weather-range")).to_have_text("최저 0° · 최고 9°")
        expect(page.locator("#tomorrow-icon")).to_have_text("❄️")
        expect(page.locator("#tomorrow-range dd")).to_have_text(["0°", "9°"])
        expect(page.locator("#hourly-strip strong")).to_have_text(["—"] * 4)
        expect(page.locator(".commute-forecast [data-feels], .commute-forecast [data-rain]")).to_have_text(["미확인"] * 4)
        expect(page.locator("#air-grade")).to_have_text("확인 불가")
        expect(page.locator("#weather-source")).to_be_visible()
        assert not errors, errors
    finally:
        context.close()


def test_fresh_today_response_cannot_extend_saved_tomorrow_lifetime(browser_and_url):
    context, page, url, errors = open_weather_page(browser_and_url, (1280, 800))
    try:
        page.goto(url)
        switch_routine(page, "하원", "after_school")
        assert_complete_forecast(page, True)
        saved_at = page.evaluate("""({key,ttl}) => {
          const row=JSON.parse(localStorage.getItem(key));
          row.tomorrowFetchedAt=Date.now()-ttl+30000;
          row.tomorrowExpiresAt=row.tomorrowFetchedAt+ttl;
          localStorage.setItem(key,JSON.stringify(row));return row.tomorrowFetchedAt;
        }""", {"key": WEATHER_KEY, "ttl": TTL_MS})
        # This successful feed contains current D values but no valid T values.
        page.route("https://api.open-meteo.com/**", lambda route: route.fulfill(json={
            "timezone": "Asia/Seoul", "current": WEATHER["current"], "current_units": WEATHER["current_units"]}))
        page.reload()
        expect(page.locator("#weather-temp")).to_have_text("7°")
        expect(page.locator("#weather-source")).to_be_visible()
        assert page.evaluate("key => JSON.parse(localStorage.getItem(key)).tomorrowFetchedAt", WEATHER_KEY) == saved_at
        page.clock.fast_forward(31000)
        expect(page.locator("#weather-cond")).to_have_text("날씨 미확인")
        expect(page.locator("#weather-temp")).to_be_hidden()
        expect(page.locator("#hourly-strip strong")).to_have_text(["—"] * 4)
        # The independent air forecast is still within its own three-hour lifetime.
        expect(page.locator("#air-grade")).to_have_text("나쁨")
        switch_routine(page, "등원", "morning")
        expect(page.locator("#weather-temp")).to_have_text("5°")
        expect(page.locator("#weather-cond")).to_have_text("맑음")
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("zero", [True, False], ids=["all-zero-is-valid", "offline-no-cache"])
def test_zero_values_and_unavailable_weather_use_shared_structure(browser_and_url, zero):
    weather, air = deepcopy(WEATHER), deepcopy(AIR)
    if zero:
        for key, values in weather["hourly"].items():
            if key != "time":
                weather["hourly"][key] = [0 if time.startswith("2026-12-05") else value
                                           for time, value in zip(weather["hourly"]["time"], values)]
        for key in ("temperature_2m_min", "temperature_2m_max", "weather_code"):
            weather["daily"][key][1] = 0
        for key in ("pm10", "pm2_5"):
            air["hourly"][key] = [0] * len(air["hourly"]["time"])
    context, page, url, errors = open_weather_page(browser_and_url, (800, 1280), weather=weather, air=air)
    try:
        if not zero:
            block_weather(page)
        page.goto(url)
        if not zero:
            expect(page.locator("#weather-cond")).to_have_text("현재 날씨 미확인")
        switch_routine(page, "하원", "after_school")
        assert_shared_weather(page)
        expect(page.locator("#date-pill")).to_have_text("2026년 12월 5일 토요일")
        if zero:
            expect(page.locator("#weather-temp")).to_be_visible()
            expect(page.locator("#weather-temp")).to_have_text("0°")
            expect(page.locator("#weather-emoji")).to_have_text("☀️")
            expect(page.locator("#weather-cond")).to_have_text("맑음")
            expect(page.locator("#weather-range")).to_have_text("최저 0° · 최고 0°")
            expect(page.locator("#tomorrow-icon")).to_have_text("☀️")
            expect(page.locator("#tomorrow-range dd")).to_have_text(["0°", "0°"])
            expect(page.locator("#hourly-strip strong")).to_have_text(["0°"] * 4)
            expect(page.locator(".commute-forecast [data-feels]")).to_have_text(["0°C"] * 2)
            expect(page.locator(".commute-forecast [data-rain]")).to_have_text(["0%"] * 2)
            expect(page.locator("#air-grade")).to_have_text("좋음")
            expect(page.locator("#air-pm25")).to_have_text("초미세 0")
        else:
            expect(page.locator("#weather-cond")).to_have_text("날씨 미확인")
            expect(page.locator("#weather-temp")).to_be_hidden()
            expect(page.locator("#weather-emoji")).to_be_hidden()
            expect(page.locator("#hourly-strip strong")).to_have_text(["—"] * 4)
            expect(page.locator("#air-grade")).to_have_text("확인 불가")
            expect(page.locator(".weather-zone")).to_have_attribute("title", re.compile("조회 미확인"))
        assert not errors, errors
    finally:
        context.close()


def test_midnight_rejects_inflight_previous_day_before_fresh_target(browser_and_url):
    now = datetime(2026, 12, 4, 14, 59, 56, tzinfo=timezone.utc)
    context, page, url, errors = open_weather_page(browser_and_url, (1280, 800), now=now)
    pending_forecasts, pending_air = [], []
    page.route("https://api.open-meteo.com/**", lambda route: pending_forecasts.append(route))
    page.route("https://air-quality-api.open-meteo.com/**", lambda route: pending_air.append(route))
    try:
        page.goto(url)
        expect(page.locator("#dashboard-shell")).to_have_attribute("data-routine-id", "morning")
        # Enter the routine before midnight; a midnight boundary intentionally cancels active gestures.
        switch_routine(page, "하원", "after_school")
        expect(page.locator("#date-pill")).to_have_attribute("datetime", "2026-12-05")
        page.clock.run_for(1200)
        expect(page.locator("#date-pill")).to_have_attribute("datetime", "2026-12-06")
        assert len(pending_forecasts) == len(pending_air) == 1
        with page.expect_request("https://api.open-meteo.com/**"), page.expect_request("https://air-quality-api.open-meteo.com/**"):
            pending_forecasts[0].fulfill(json=WEATHER)
            pending_air[0].fulfill(json=AIR)
        expect(page.locator("#weather-temp")).to_be_hidden()
        expect(page.locator("#air-pm25")).to_be_hidden()
        assert page.evaluate("key => localStorage.getItem(key)", WEATHER_KEY) is None
        assert page.evaluate("key => localStorage.getItem(key)", AIR_KEY) is None
        assert len(pending_forecasts) == len(pending_air) == 2
        fresh_weather, fresh_air = deepcopy(WEATHER), deepcopy(AIR)
        fresh_weather["current"]["time"] = fresh_air["current"]["time"] = "2026-12-05T00:00"
        pending_forecasts[1].fulfill(json=fresh_weather)
        pending_air[1].fulfill(json=fresh_air)
        expect(page.locator("#weather-temp")).to_have_text("60°")
        expect(page.locator("#weather-cond")).to_have_text("뇌우")
        expect(page.locator("#weather-emoji")).to_have_text("⛈️")
        expect(page.locator("#tomorrow-date")).to_have_attribute("datetime", "2026-12-06")
        expect(page.locator("#tomorrow-range dd")).to_have_text(["60°", "90°"])
        expect(page.locator("#hourly-strip strong")).to_have_text(["69°", "72°", "75°", "78°"])
        expect(page.locator("#commute-09 [data-feels]")).to_have_text("79°C")
        expect(page.locator("#commute-16 [data-feels]")).to_have_text("86°C")
        expect(page.locator(".commute-forecast [data-rain]")).to_have_text(["99%"] * 2)
        expect(page.locator("#air-grade")).to_have_text("매우나쁨")
        expect(page.locator("#air-pm25")).to_have_text("초미세 100")
        assert_shared_weather(page)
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
