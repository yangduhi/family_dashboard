"""Synthetic Open-Meteo cases. No network, operational records or private data."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / "web/routine_weather.js").as_uri() + "?release=v27"


def run_weather(js: str):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", f"const m = await import({json.dumps(MODULE)});\n" + js],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def test_seoul_tomorrow_uses_calendar_day_including_friday_and_year_end():
    assert run_weather("""
      console.log(JSON.stringify([
        '2026-12-04T14:59:59Z', '2026-12-04T15:00:00Z',
        '2026-12-31T14:59:59Z', '2026-12-31T15:00:00Z',
      ].map(value => m.tomorrowDateKey(Date.parse(value)))));
    """) == ["2026-12-05", "2026-12-06", "2027-01-01", "2027-01-02"]


def test_forecast_preserves_target_date_zero_partial_and_exact_hours():
    actual = run_weather("""
      const now = Date.parse('2026-12-01T07:10:00Z');
      const payload = {
        timezone: 'Asia/Seoul',
        daily: {time: ['2026-12-01','2026-12-02'], weather_code: [61, 0],
          temperature_2m_min: [90, 0], temperature_2m_max: [99, 12]},
        hourly: {time: ['2026-12-01T09:00','2026-12-02T09:00','2026-12-02T12:30',
          '2026-12-02T15:00','2026-12-02T18:00'], temperature_2m: [99, 0, 99, '12', 8]},
      };
      console.log(JSON.stringify(m.normalizeTomorrowForecast(payload, now)));
    """)
    assert actual == {"date": "2026-12-02", "code": 0, "min": 0, "max": 12,
                      "hourly": [0, None, None, 8]}


def test_missing_daily_keeps_hourly_and_invalid_range_does_not_erase_hours():
    results = run_weather("""
      const now = Date.parse('2026-12-01T07:10:00Z');
      const hourly = {time: ['2026-12-02T09:00','2026-12-02T12:00','2026-12-02T15:00','2026-12-02T18:00'],
        temperature_2m: [-2, 0, 4, 1]};
      const payloads = [
        {hourly},
        {hourly, daily: {time:['2026-12-02'],weather_code:[999],temperature_2m_min:[12],temperature_2m_max:[4]}},
        {hourly, daily: {time:['2026-12-02'],weather_code:['0'],temperature_2m_min:[null],temperature_2m_max:[0]}},
        {hourly, hourly_units:{temperature_2m:'°F'}},
        {hourly, timezone:'UTC'},
        {hourly:{time:[null],temperature_2m:[NaN]}}, null, false,
      ];
      console.log(JSON.stringify(payloads.map(p => m.normalizeTomorrowForecast(p, now))));
    """)
    assert results[0]["hourly"] == results[1]["hourly"] == [-2, 0, 4, 1]
    assert results[1]["min"] is results[1]["max"] is results[1]["code"] is None
    assert results[2]["max"] == 0
    assert results[2]["min"] is results[2]["code"] is None
    assert all(row["hourly"] == [None] * 4 for row in results[3:])


def test_cache_three_hour_boundary_future_wrong_position_and_legacy_daily_only():
    rows = run_weather("""
      const now = Date.parse('2026-12-01T07:10:00Z');
      const base = {locationId:'seoul',fetchedAt:now-m.FORECAST_MAX_AGE_MS,
        tomorrow:{date:'2026-12-02',code:0,min:0,max:12}};
      const opts = {now,positionKey:'seoul'};
      console.log(JSON.stringify([
        m.readCachedTomorrow(base,opts),
        m.readCachedTomorrow({...base,fetchedAt:base.fetchedAt-1},opts),
        m.readCachedTomorrow({...base,fetchedAt:now+1},opts),
        m.readCachedTomorrow(base,{...opts,positionKey:'elsewhere'}),
        m.readCachedTomorrow({...base,tomorrow:{...base.tomorrow,date:'2026-12-03'}},opts),
        m.readCachedTomorrow({...base,expiresAt:now-1},opts),
        m.readCachedTomorrow({...base,fetchedAt:'123'},opts),
      ]));
    """)
    assert rows[0]["tomorrow"]["hourly"] == [None] * 4
    assert rows[0]["cached"] is True
    assert rows[0]["source"] == "Open-Meteo"
    assert rows[0]["positionKey"] == "seoul"
    assert rows[0]["expiresAt"] - rows[0]["fetchedAt"] == 10_800_000
    assert rows[1:] == [None] * 6


def test_shared_feed_midnight_discards_old_response_then_notifies_new_target_once():
    result = run_weather("""
      let now = Date.parse('2026-12-01T14:59:59Z');
      const notices = [], writes = [];
      const c = m.createRoutineWeatherController({root:null,now:()=>now,positionKey:'seoul',
        onTargetChange:t=>notices.push(t),writeCache:r=>writes.push(r)});
      c.setRoutine('after_school');
      const old = c.beginRequest();
      now += 2000;
      c.refresh(); c.setRoutine('morning'); c.setRoutine('after_school');
      const whilePending = notices.length;
      const acceptedOld = c.update({forecast:{daily:{time:['2026-12-02'],weather_code:[0]}},
        fetchedAt:now,positionKey:'seoul',target:old});
      const fresh = c.beginRequest();
      const acceptedNew = c.update({forecast:{daily:{time:['2026-12-03'],weather_code:[61]}},
        fetchedAt:now,positionKey:'seoul',target:fresh});
      for(let i=0;i<20;i++){c.setRoutine(i%2?'morning':'after_school');c.refresh();}
      console.log(JSON.stringify({whilePending,acceptedOld,acceptedNew,notices,writes,report:c.report()}));
    """)
    assert result["whilePending"] == 1
    assert result["acceptedOld"] is False
    assert result["acceptedNew"] is True
    assert [n["date"] for n in result["notices"]] == ["2026-12-02", "2026-12-03"]
    assert len(result["writes"]) == 1
    assert result["report"]["tomorrow"]["date"] == "2026-12-03"
    assert result["report"]["tomorrow"]["code"] == 61


def test_location_race_failure_fallback_expiry_and_destroy():
    result = run_weather("""
      let now = Date.parse('2026-12-01T07:10:00Z');
      const notices = [];
      const c = m.createRoutineWeatherController({root:null,now:()=>now,positionKey:'a',
        onTargetChange:t=>notices.push(t)});
      c.refresh();const a=c.beginRequest();c.setPosition('b');
      const oldAccepted=c.update({forecast:{},positionKey:'a',target:a});
      const b=c.beginRequest();
      const newAccepted=c.update({forecast:{daily:{time:['2026-12-02'],weather_code:[0],
        temperature_2m_min:[0],temperature_2m_max:[4]}},positionKey:'b',target:b});
      const next=c.beginRequest();c.fail(a);const alive=c.beginRequest()===next;
      c.fail(next);const fallback=c.report();now+=m.FORECAST_MAX_AGE_MS+1;
      c.refresh();const expired=c.report();c.destroy();c.setPosition('c');
      console.log(JSON.stringify({oldAccepted,newAccepted,alive,fallback,expired,notices,
        disposedRequest:c.beginRequest()}));
    """)
    assert result["oldAccepted"] is False
    assert result["newAccepted"] is result["alive"] is True
    assert result["fallback"]["cached"] is True
    assert result["fallback"]["positionKey"] == "b"
    assert result["fallback"]["tomorrow"]["min"] == 0
    assert result["expired"] is result["disposedRequest"] is None
    assert [n["positionKey"] for n in result["notices"]] == ["a", "b"]


def test_invalid_cached_timestamp_cannot_block_a_fresh_report_or_relabel_old_target():
    results = run_weather("""
      const now = Date.parse('2026-12-01T07:10:00Z');
      const results = [now+1000,'invalid'].map(fetchedAt=>{
        const c=m.createRoutineWeatherController({root:null,now:()=>now,positionKey:'seoul',
          cache:{positionKey:'seoul',fetchedAt,tomorrow:{date:'2026-12-02',code:61}}});
        const fresh=c.beginRequest();
        c.update({forecast:{daily:{time:['2026-12-02'],weather_code:[0]}},target:fresh});
        const old=c.beginRequest();
        const accepted=c.update({forecast:{tomorrow:{date:'2026-12-01',code:61}},target:old});
        return {accepted,report:c.report()};
      });
      console.log(JSON.stringify(results));
    """)
    for result in results:
        assert result["accepted"] is False
        assert result["report"]["tomorrow"]["code"] == 0
        assert result["report"]["tomorrow"]["date"] == "2026-12-02"
