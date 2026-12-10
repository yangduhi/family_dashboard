"""Synthetic presentation/audio regression and reproducible ready-3 derivative.

Regenerate only the owned asset:
  python tests/test_routine_feedback.py --generate-ready3
Source: the repository's existing synthesized web/audio/ready.wav (no new audio source).
Detect isolated PCM sound regions, remove the fourth chime, preserve every other sample.
"""
from __future__ import annotations

import array
import json
import re
import subprocess
import sys
import wave
from pathlib import Path
from urllib.parse import urlparse

import pytest
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def _wav(path: Path):
    with wave.open(str(path), "rb") as source:
        params = source.getparams()
        assert params.nchannels == 1 and params.sampwidth == 2
        pcm = array.array("h", source.readframes(source.getnframes()))
        if sys.byteorder != "little":
            pcm.byteswap()
        return params, pcm


def _sound_regions(pcm, rate):
    """Group nonzero samples, merging waveform zero crossings but not silent gaps."""
    groups = []
    for index, value in enumerate(pcm):
        if value == 0:
            continue
        if not groups or index - groups[-1][1] > rate * .02:
            groups.append([index, index + 1])
        else:
            groups[-1][1] = index + 1
    return groups


def generate_ready3() -> None:
    params, pcm = _wav(ROOT / "web/audio/ready.wav")
    regions = _sound_regions(pcm, params.framerate)
    assert len(regions) == 5, "Expected four isolated chimes and the existing finale"
    start, end = regions[3]
    pcm[start:end] = array.array("h", [0]) * (end - start)
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(ROOT / "web/audio/ready-3.wav"), "wb") as target:
        target.setparams(params)
        target.writeframes(pcm.tobytes())


def run_js(js: str):
    result = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT,
                            capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def test_ready3_contains_exactly_three_chimes_and_preserves_original_finale():
    params, original = _wav(ROOT / "web/audio/ready.wav")
    new_params, derivative = _wav(ROOT / "web/audio/ready-3.wav")
    assert new_params == params
    original_regions = _sound_regions(original, params.framerate)
    derivative_regions = _sound_regions(derivative, params.framerate)
    assert derivative_regions == original_regions[:3] + original_regions[4:]
    start, end = original_regions[3]
    assert derivative[:start] == original[:start]
    assert derivative[end:] == original[end:]
    assert all(value == 0 for value in derivative[start:end])
    # The wave apex is 43% of 240ms after each jump starts; existing chime attacks align.
    for region, delay in zip(derivative_regions[:3], [.6, .865, 1.13]):
        assert region[0] / params.framerate == pytest.approx(delay + .24 * .43, abs=.004)
    assert original_regions[3][1] / params.framerate < 1.67
    assert original_regions[4][0] / params.framerate > 1.7


def test_audio_unlock_commit_delay_three_four_sequence_hidden_and_stop():
    module_url = (ROOT / "web/stamp-audio.js").as_uri() + "?release=v41"
    result = run_js("""
      let clock=0;const starts=[],stops=[],requests=[];
      globalThis.performance={now:()=>clock};globalThis.document={hidden:false};
      class AudioContext {
        constructor(){this.state='suspended';this.currentTime=10;}
        async resume(){this.state='running';}
        createBufferSource(){return {connect(){},disconnect(){},
          start(...args){starts.push({name:this.buffer.name,args,running:ctx.state==='running'});},
          stop(){stops.push(this.buffer.name);}};}
      }
      let ctx;
      globalThis.window={AudioContext:class extends AudioContext{constructor(){super();ctx=this;}},
        OfflineAudioContext:class{async decodeAudioData(data){return {name:data,duration:data.includes('paper')?.09:data.includes('stamp')?.315:2.44};}}};
      globalThis.fetch=async url=>{requests.push(String(url));return {ok:true,arrayBuffer:async()=>String(url)};};
      const {createStampAudio}=await import(MODULE_URL);
      const audio=createStampAudio();await audio.unlock();const silent=starts.length;
      clock+=700;await audio.stamp({completionCount:3,finale:true});
      await audio.stamp({completionCount:4,finale:false});
      await audio.stamp({completionCount:0,finale:true});
      await audio.undo();await audio.stamp('sequence');
      document.hidden=true;await audio.stamp({completionCount:3,finale:true});
      audio.stop();console.log(JSON.stringify({silent,starts,stops,requests}));
    """.replace("MODULE_URL", json.dumps(module_url)))
    assert result["silent"] == 0
    starts = result["starts"]
    assert len(starts) == 8
    assert "ready-3.wav" in starts[1]["name"]
    assert "ready.wav" in starts[3]["name"]
    assert starts[3]["args"][2] == pytest.approx(1.67)
    assert "stamp.wav" in starts[4]["name"]
    assert "paper.wav" in starts[5]["name"]
    assert starts[7]["args"][2] == pytest.approx(1.67)
    assert all(cue["running"] for cue in starts)
    assert all("release=v41" in request for request in result["requests"])
    assert result["stops"]


@pytest.fixture(scope="module")
def synthetic_browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def _open_shell(browser, size, theme="babyshark"):
    context = browser.new_context(viewport={"width": size[0], "height": size[1]},
                                  timezone_id="Asia/Seoul", reduced_motion="reduce")
    html = (ROOT / "web/index.html").read_text(encoding="utf-8")
    html = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.S)
    html = re.sub(r'<link\b[^>]*(?:https://|rel="manifest")[^>]*>', "", html)

    def route(request):
        parsed = urlparse(request.request.url)
        path = ROOT / "web" / parsed.path.lstrip("/")
        if parsed.netloc != "synthetic.test":
            request.fulfill(status=404, body="")
        elif parsed.path == "/":
            request.fulfill(content_type="text/html; charset=utf-8", body=html)
        elif path.is_file() and path.resolve().is_relative_to((ROOT / "web").resolve()):
            mime = "text/javascript" if path.suffix == ".js" else "text/css" if path.suffix == ".css" else "application/octet-stream"
            request.fulfill(content_type=mime, body=path.read_bytes())
        else:
            request.fulfill(status=404, body="")

    context.route("**/*", route)
    page = context.new_page()
    page.goto("http://synthetic.test/")
    page.evaluate("""async theme => {
      document.documentElement.dataset.theme=theme;
      window.presentation=await import('/after_school_view.js?release=v41');
      const steps=presentation.AFTER_SCHOOL_STEPS;
      document.querySelector('#cards-grid').innerHTML=steps.map((s,i)=>
        `<article class="step-card ${i?'is-locked':'is-active'}" data-step-id="${s.id}" data-step-state="pending">
          <div class="step-card-head"><span class="step-num-badge">${i+1}</span><div class="active-helper"><span class="active-speech">${i?'대기':'지금'}</span></div></div>
          <div class="step-art-wrap"><div class="step-art">${presentation.afterSchoolArt(s.id)}</div><div class="stamp-overlay"><div class="stamp-badge-inner">참 잘했어요</div></div></div>
          <h2 class="step-title">${s.title}</h2><div class="step-action-slot">${i?'<span class="locked-caption">순서 기다리는 중</span>':'<button class="stamp-cta-btn">👆 완료! 도장 찍기</button>'}</div>
        </article>`).join('');
      window.view={activeStepId:'shoes_away',doneCount:0,skippedCount:0,isComplete:false};
      // Take both mode measurements with the same font metrics.
      await document.fonts.load('400 16px "Pretendard Offline"');
      await document.fonts.ready;
    }""", theme)
    return context, page


@pytest.mark.parametrize("size", [(1280, 800), (800, 1280)])
@pytest.mark.parametrize("theme", ["babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot"])
def test_r6_shell_shared_geometry_and_restoration(synthetic_browser, size, theme):
    context, page = _open_shell(synthetic_browser, size, theme)
    try:
        before = page.locator("#cards-grid").bounding_box()
        assert before
        page.evaluate("""() => {
          presentation.applyRoutineShell({context:{routineId:'after_school'},view,themeId:document.documentElement.dataset.theme});
        }""")
        after = page.locator("#cards-grid").bounding_box()
        assert after and after["x"] == pytest.approx(before["x"], abs=1)
        assert after["width"] == pytest.approx(before["width"], abs=1)
        header = page.locator(".header-band").bounding_box()
        clock = page.locator("#clock-home").bounding_box()
        weather = page.locator(".weather-zone").bounding_box()
        assert header and clock and weather
        assert after["y"] - (header["y"] + header["height"]) < 20
        if size[0] <= 840:
            assert weather["y"] >= clock["y"] + clock["height"] - 1
        else:
            assert weather["x"] > clock["x"] + clock["width"]
        assert page.locator(".progress-band").bounding_box() is None
        assert page.locator(".weather-zone").count() == 1
        assert page.locator(".weather-zone > .weather-main-row").is_visible()
        assert page.locator("#after-school-status").inner_text() == ""
        page.evaluate("""() => {
          presentation.applyRoutineShell({context:{routineId:'after_school'},view,announce:true});
          for(let i=0;i<10;i++) presentation.applyRoutineShell({context:{routineId:'after_school'},view});
        }""")
        assert page.locator("#after-school-status").inner_text() == "신발을 벗고 가지런히 놓아요 · 0개 완료 · 0개 생략"
        assert page.locator("#after-school-weather").count() == 0
        overflow = page.evaluate("""() => [...document.querySelectorAll('#cards-grid,.step-title,.stamp-cta-btn,.header-band,.weather-zone')]
          .some(e=>{const r=e.getBoundingClientRect();return r.x<0||r.y<0||r.right>innerWidth+1||r.bottom>innerHeight+1;})""")
        assert overflow is False
        page.evaluate("""() => {
          presentation.applyRoutineShell({context:{routineId:'morning'}});
        }""")
        assert page.locator(".progress-band").is_visible()
        assert page.locator("#after-school-weather").count() == 0
        assert page.locator(".weather-zone > .weather-main-row").is_visible()
        assert page.locator("#cards-grid").bounding_box()["y"] == pytest.approx(before["y"], abs=1)
    finally:
        context.close()


def test_completion_effects_follow_display_order_skip_and_do_not_start_on_render(synthetic_browser):
    context, page = _open_shell(synthetic_browser, (1280, 800))
    try:
        result = page.evaluate("""() => {
          const cards=[...document.querySelectorAll('.step-card')];
          cards.forEach((c,i)=>c.dataset.stepState=i===1?'skipped':'done');
          const count=presentation.applyCompletionFeedback({completionStepIds:['wash_hands','outerwear_away','shoes_away','bag_away'],playFinale:true});
          const delays=cards.map(c=>c.style.getPropertyValue('--stamp-wave-delay'));
          const skippedClasses=cards[1].className;
          presentation.clearCompletionFeedback();
          presentation.applyRoutineShell({context:{routineId:'after_school'},view:{doneCount:3,skippedCount:1,isComplete:true},announce:true});
          return {count,delays,skippedClasses,live:document.querySelector('#after-school-status').textContent,
            activeEffects:document.querySelectorAll('.stamp-sequence,.final-celebration').length,
            unknown: presentation.afterSchoolArt('__proto__')};
        }""")
        assert result["count"] == 3
        assert result["delays"] == ["600ms", "", "865ms", "1130ms"]
        assert "stamp-sequence" not in result["skippedClasses"]
        assert result["live"] == "정리 끝! 이제 편하게 놀아요 · 3개 완료 · 1개 생략"
        assert result["activeEffects"] == 0
        assert result["unknown"] == ""
        assert page.evaluate("""() => {
          const cards=[...document.querySelectorAll('.step-card')];
          cards.forEach(c=>c.dataset.stepState='done');
          presentation.applyCompletionFeedback({completionStepIds:cards.map(c=>c.dataset.stepId),playFinale:false});
          return cards.map(c=>c.style.getPropertyValue('--stamp-wave-delay'));
        }""") == ["600ms", "865ms", "1130ms", "1395ms"]
    finally:
        context.close()


def test_weather_controller_partial_zero_saved_expiry_and_midnight_without_dom():
    module = (ROOT / "web/routine_weather.js").as_uri() + "?release=v41"
    result = run_js("const m=await import(" + json.dumps(module) + ");" + """
      let now=Date.parse('2026-12-04T10:30:00Z');
      const writes=[],notices=[];
      const c=m.createRoutineWeatherController({root:null,now:()=>now,positionKey:'seoul',
        writeCache:r=>writes.push(r),onTargetChange:t=>notices.push(t)});
      c.setRoutine('after_school');
      const accepted=c.update({target:c.beginRequest(),forecast:{
        daily_units:{weather_code:'wmo code',temperature_2m_min:'°C',temperature_2m_max:'°C'},
        hourly_units:{temperature_2m:'°C',weather_code:'wmo code',apparent_temperature:'°C',precipitation_probability:'%'},
        daily:{time:['2026-12-04','2026-12-05','2026-12-06'],
          weather_code:[0,999,95],temperature_2m_min:[50,12,70],temperature_2m_max:[60,4,80]},
        hourly:{time:['2026-12-04T09:00','2026-12-05T09:00','2026-12-05T12:30','2026-12-05T15:30','2026-12-06T18:00'],
          temperature_2m:[90,0,99,99,90],apparent_temperature:[90,0,99,99,90],
          precipitation_probability:[90,0,99,99,90],weather_code:[95,0,95,95,95]}}});
      c.fail(c.beginRequest());const saved=c.report();
      for(let i=0;i<10;i++) c.setRoutine(i%2?'after_school':'morning');
      const unchanged=c.report();now+=m.FORECAST_MAX_AGE_MS;const boundary=c.report();
      now++;c.refresh();const expired=c.report();
      now=Date.parse('2026-12-04T14:59:59Z');const old=c.beginRequest();
      now+=2000;c.refresh();const rejected=c.update({target:old,forecast:{}});
      const fresh=c.beginRequest();c.fail(old);const pending=c.beginRequest()===fresh;
      c.update({target:fresh,forecast:{daily_units:{weather_code:'wmo code'},daily:{time:['2026-12-06'],weather_code:[61]}}});
      console.log(JSON.stringify({accepted,saved,unchanged,boundary,expired,rejected,pending,
        final:c.report(),writes:writes.length,notices}));
    """)
    assert result["accepted"] is True
    saved = result["saved"]
    assert saved["tomorrow"]["hourly"] == [0, None, None, None]
    assert saved["tomorrow"]["code"] is saved["tomorrow"]["min"] is saved["tomorrow"]["max"] is None
    assert saved["cached"] is True
    assert saved["positionKey"] == "seoul"
    assert saved["expiresAt"] - saved["fetchedAt"] == 10_800_000
    assert result["unchanged"] == result["boundary"] == saved
    assert result["expired"] is None
    assert result["rejected"] is False
    assert result["pending"] is True
    assert result["final"]["tomorrow"]["date"] == "2026-12-06"
    assert result["final"]["tomorrow"]["code"] == 61
    assert result["writes"] == 2
    assert [row["date"] for row in result["notices"]] == ["2026-12-05", "2026-12-06"]


def test_weather_cache_exact_ttl_location_and_request_ownership_without_dom():
    module = (ROOT / "web/routine_weather.js").as_uri() + "?release=v41"
    result = run_js("const m=await import(" + json.dumps(module) + ");" + """
      let now=Date.parse('2026-12-04T10:30:00Z');
      const base={source:'Open-Meteo',locationId:'seoul',fetchedAt:now-m.FORECAST_MAX_AGE_MS,
        tomorrow:{date:'2026-12-05',code:0,min:0,max:9,hourly:[0,null,4,1],
          byHour:{19:{tempC:0,weatherCode:0}},commute:{9:{feelsLike:0,rain:0}}}};
      const opts={now,positionKey:'seoul'};
      const cases=[base,{...base,fetchedAt:base.fetchedAt-1},{...base,fetchedAt:now+1},
        {...base,locationId:'other'}, {...base,tomorrow:{...base.tomorrow,date:'2026-12-06'}},
        {...base,expiresAt:now-1}, {...base,source:'other'}, {...base,fetchedAt:'0'}];
      const read=cases.map(row=>m.readCachedTomorrow(row,opts));
      const writes=[];
      const c=m.createRoutineWeatherController({root:null,now:()=>now,positionKey:'seoul',
        cache:base,writeCache:r=>writes.push(r)});
      const old=c.beginRequest();c.setPosition('other');const fresh=c.beginRequest();
      const stale=c.update({target:old,positionKey:'seoul',forecast:{tomorrow:base.tomorrow}});
      c.fail(old);const owns=c.beginRequest()===fresh;
      const accepted=c.update({target:fresh,positionKey:'other',forecast:{tomorrow:base.tomorrow}});
      c.fail(c.beginRequest());const saved=c.report();
      c.setPosition('seoul');const noCrossLocation=c.report();c.destroy();
      console.log(JSON.stringify({read,stale,owns,accepted,saved,noCrossLocation,writes:writes.length,
        disposed:c.beginRequest()}));
    """)
    first = result["read"][0]
    assert first["cached"] is True
    assert first["expiresAt"] - first["fetchedAt"] == 10_800_000
    assert first["tomorrow"]["byHour"]["19"] == {"tempC": 0, "weatherCode": 0}
    assert first["tomorrow"]["commute"]["9"] == {"feelsLike": 0, "rain": 0}
    assert result["read"][1:] == [None] * 7
    assert result["stale"] is False
    assert result["owns"] is result["accepted"] is True
    assert result["saved"]["positionKey"] == "other"
    assert result["saved"]["cached"] is True
    assert result["noCrossLocation"] is result["disposed"] is None
    assert result["writes"] == 1


if __name__ == "__main__":
    if sys.argv[1:] != ["--generate-ready3"]:
        raise SystemExit("Use --generate-ready3 to regenerate the owned derivative asset")
    generate_ready3()
