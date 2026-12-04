"""Synthetic Open-Meteo cases. No network, operational records or private data."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / "web/routine_weather.js").as_uri() + "?release=v33"
UNITS = """
const units = {
  timezone: 'Asia/Seoul', utc_offset_seconds: 32400,
  daily_units: {weather_code: 'wmo code', temperature_2m_min: '°C', temperature_2m_max: '°C'},
  hourly_units: {temperature_2m: '°C', weather_code: 'wmo code', apparent_temperature: '°C',
    precipitation_probability: '%', pm10: 'μg/m³', pm2_5: 'μg/m³'},
};
"""


def run_weather(js: str):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", f"const m = await import({json.dumps(MODULE)});\n" + UNITS + js],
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
        ...units,
        daily: {time: ['2026-12-01','2026-12-02'], weather_code: [61, 0],
          temperature_2m_min: [90, 0], temperature_2m_max: [99, 12]},
        hourly: {time: ['2026-12-01T09:00','2026-12-02T09:00','2026-12-02T12:30',
          '2026-12-02T15:00','2026-12-02T18:00'], temperature_2m: [99, 0, 99, '12', 8]},
      };
      console.log(JSON.stringify(m.normalizeTomorrowForecast(payload, now)));
    """)
    assert actual == {"date": "2026-12-02", "code": 0, "min": 0, "max": 12,
                      "hourly": [0, None, None, 8],
                      "byHour": {"9": {"tempC": 0, "weatherCode": None},
                                 "15": {"tempC": None, "weatherCode": None},
                                 "18": {"tempC": 8, "weatherCode": None}},
                      "commute": {"9": {"feelsLike": None, "rain": None},
                                  "16": {"feelsLike": None, "rain": None}}}


def test_missing_daily_keeps_hourly_and_invalid_range_does_not_erase_hours():
    results = run_weather("""
      const now = Date.parse('2026-12-01T07:10:00Z');
      const hourly = {time: ['2026-12-02T09:00','2026-12-02T12:00','2026-12-02T15:00','2026-12-02T18:00'],
        temperature_2m: [-2, 0, 4, 1]};
      const payloads = [
        {...units, hourly},
        {...units, hourly, daily: {time:['2026-12-02'],weather_code:[999],temperature_2m_min:[12],temperature_2m_max:[4]}},
        {...units, hourly, daily: {time:['2026-12-02'],weather_code:['0'],temperature_2m_min:[null],temperature_2m_max:[0]}},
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
    assert rows[0]["tomorrow"]["byHour"] == {}
    assert rows[0]["tomorrow"]["commute"] == {
        "9": {"feelsLike": None, "rain": None}, "16": {"feelsLike": None, "rain": None}}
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
      const acceptedOld = c.update({forecast:{...units,daily:{time:['2026-12-02'],weather_code:[0]}},
        fetchedAt:now,positionKey:'seoul',target:old});
      const fresh = c.beginRequest();
      const acceptedNew = c.update({forecast:{...units,daily:{time:['2026-12-03'],weather_code:[61]}},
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
      const newAccepted=c.update({forecast:{...units,daily:{time:['2026-12-02'],weather_code:[0],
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
        c.update({forecast:{...units,daily:{time:['2026-12-02'],weather_code:[0]}},target:fresh});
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


def test_all_tomorrow_hours_include_representative_hour_and_commute_without_fallback():
    result = run_weather("""
      const now = Date.parse('2026-12-01T10:30:00Z'); // Seoul 19:30 -> T19:00
      const times = ['2026-12-01T19:00', '2026-12-03T19:00',
        ...Array.from({length:24},(_,h)=>`2026-12-02T${String(h).padStart(2,'0')}:00`)];
      const p = {...units,
        daily:{time:['2026-12-01','2026-12-02','2026-12-03'],weather_code:[61,0,99],
          temperature_2m_min:[-90,0,-80],temperature_2m_max:[90,24,80]},
        hourly:{time:times,temperature_2m:[90,80,...Array.from({length:24},(_,h)=>h)],
          weather_code:[99,99,...Array(24).fill(0)],
          apparent_temperature:[90,80,...Array.from({length:24},(_,h)=>h-9)],
          precipitation_probability:[90,80,...Array(24).fill(0)]}};
      console.log(JSON.stringify(m.normalizeTomorrowForecast(p,now)));
    """)
    assert result["date"] == "2026-12-02"
    assert (result["code"], result["min"], result["max"]) == (0, 0, 24)
    assert result["hourly"] == [9, 12, 15, 18]
    assert set(result["byHour"]) == {str(hour) for hour in range(24)}
    assert result["byHour"]["19"] == {"tempC": 19, "weatherCode": 0}
    assert result["commute"] == {"9": {"feelsLike": 0, "rain": 0},
                                  "16": {"feelsLike": 7, "rain": 0}}


def test_forecast_units_missing_units_ranges_and_codes_are_validated_independently():
    rows = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');
      const p={...units,daily:{time:['2026-12-02'],weather_code:[61],
        temperature_2m_min:[-2],temperature_2m_max:[4]},
        hourly:{time:['2026-12-02T09:00','2026-12-02T16:00','2026-12-02T19:00'],
          temperature_2m:[0,999,-999],weather_code:[0,999,'61'],
          apparent_temperature:[999,0],precipitation_probability:[-1,101]}};
      console.log(JSON.stringify([
        p,
        {...p,daily_units:{...units.daily_units,temperature_2m_min:'°F',weather_code:'text'},
          hourly_units:{...units.hourly_units,temperature_2m:'°F',weather_code:'text',
            apparent_temperature:'K',precipitation_probability:'mm'}},
        {...p,daily_units:undefined,hourly_units:undefined},
        {...p,utc_offset_seconds:0}, {...p,timezone:'UTC'}, {...p,error:true},
      ].map(p=>m.normalizeTomorrowForecast(p,now))));
    """)
    assert rows[0]["byHour"]["9"] == {"tempC": 0, "weatherCode": 0}
    assert rows[0]["byHour"]["16"] == rows[0]["byHour"]["19"] == {
        "tempC": None, "weatherCode": None}
    assert rows[0]["commute"] == {"9": {"feelsLike": None, "rain": None},
                                  "16": {"feelsLike": 0, "rain": None}}
    assert rows[1]["min"] is rows[1]["code"] is None
    assert rows[1]["max"] == 4
    for row in [rows[1], *rows[3:]]:
        assert row["hourly"] == [None] * 4
        assert all(value is None for pair in row["byHour"].values() for value in pair.values())
    assert rows[2] == rows[0]


def test_exact_dates_and_unique_full_hours_reject_today_day_after_and_ambiguous_rows():
    result = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');
      const p={...units,daily:{time:['2026-12-01','2026-12-03'],weather_code:[0,61],
        temperature_2m_min:[-5,-2],temperature_2m_max:[5,2]},hourly:{
        time:['2026-12-01T19:00','2026-12-03T19:00','2026-12-02T19:30',
          '2026-12-02T24:00','2026-12-02T19:00Z','2026-12-02T09:00','2026-12-02T09:00',
          '2026-12-02T16:00'],
        temperature_2m:Array(8).fill(9),weather_code:Array(8).fill(61),
        apparent_temperature:Array(8).fill(5),precipitation_probability:Array(8).fill(0)}};
      const duplicateDaily={...p,daily:{time:['2026-12-02','2026-12-02'],weather_code:[0,61]}};
      console.log(JSON.stringify([p,duplicateDaily].map(p=>m.normalizeTomorrowForecast(p,now))));
    """)
    for row in result:
        assert row["code"] is row["min"] is row["max"] is None
        assert row["hourly"] == [None] * 4
        assert row["byHour"] == {"16": {"tempC": 9, "weatherCode": 61}}
        assert row["commute"]["9"] == {"feelsLike": None, "rain": None}
        assert row["commute"]["16"] == {"feelsLike": 5, "rain": 0}


def test_air_uses_only_target_full_hours_and_valid_mass_concentrations():
    rows = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');
      const p={...units,current:{time:'2026-12-01T19:00',pm10:999,pm2_5:999},hourly:{
        time:['2026-12-01T19:00','2026-12-03T19:00','2026-12-02T19:00',
          '2026-12-02T20:00','2026-12-02T21:00','2026-12-02T22:30'],
        pm10:[999,999,0,-1,30,99],pm2_5:[999,999,0,'12',null,99]}};
      console.log(JSON.stringify([
        p, {...p,hourly_units:{pm10:'mg/m³',pm2_5:'µg/m³'}},
        {...p,hourly_units:undefined}, {...p,timezone:'UTC'}, {...p,error:true},
        {...p,hourly:undefined}, null,
      ].map(p=>m.normalizeTomorrowAir(p,now))));
    """)
    assert rows[0] == {"date": "2026-12-02", "byHour": {
        "19": {"pm10": 0, "pm25": 0}, "20": {"pm10": None, "pm25": None},
        "21": {"pm10": 30, "pm25": None}}}
    assert rows[1]["byHour"]["19"] == {"pm10": None, "pm25": 0}
    assert rows[2] == rows[0]
    assert all(row == {"date": "2026-12-02", "byHour": {}} for row in rows[3:])


def test_air_midnight_and_duplicate_rows_never_relabel_old_data():
    rows = run_weather("""
      const p={...units,hourly:{time:['2026-12-02T00:00','2026-12-02T19:00',
        '2026-12-02T19:00','2026-12-03T00:00'],pm10:[0,10,20,30],pm2_5:[0,1,2,3]}};
      console.log(JSON.stringify(['2026-12-01T14:59:59Z','2026-12-01T15:00:00Z']
        .map(t=>m.normalizeTomorrowAir(p,Date.parse(t)))));
    """)
    assert rows == [{"date": "2026-12-02", "byHour": {"0": {"pm10": 0, "pm25": 0}}},
                    {"date": "2026-12-03", "byHour": {"0": {"pm10": 30, "pm25": 3}}}]


def test_cache_sanitizes_legacy_missing_values_without_synthesizing_representative_hours():
    row = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');
      const cache={source:'Open-Meteo',positionKey:'seoul',fetchedAt:now,tomorrow:{date:'2026-12-02',
        code:'0',min:4,max:-2,hourly:[0,999,null,'12'],
        byHour:{19:{tempC:0,weatherCode:0},20:{tempC:999,weatherCode:999},24:{tempC:5,weatherCode:0}},
        commute:{9:{feelsLike:0,rain:0},16:{feelsLike:'0',rain:101}}}};
      const clean=m.readCachedTomorrow(cache,{now,positionKey:'seoul'});
      clean.tomorrow.byHour[19].tempC=80;
      console.log(JSON.stringify(m.readCachedTomorrow(cache,{now,positionKey:'seoul'}).tomorrow));
    """)
    assert row["code"] is row["min"] is row["max"] is None
    assert row["hourly"] == [0, None, None, None]
    assert row["byHour"] == {"19": {"tempC": 0, "weatherCode": 0},
                              "20": {"tempC": None, "weatherCode": None}}
    assert row["commute"] == {"9": {"feelsLike": 0, "rain": 0},
                               "16": {"feelsLike": None, "rain": None}}


def test_cache_expiry_source_and_midnight_are_checked_without_extending_ttl():
    rows = run_weather("""
      const now=Date.parse('2026-12-01T14:59:59Z');
      const base={positionKey:'seoul',fetchedAt:now-1000,expiresAt:now,
        tomorrow:{date:'2026-12-02',code:0,min:0}};
      const opts={now,positionKey:'seoul'};
      console.log(JSON.stringify([
        m.readCachedTomorrow(base,opts),
        m.readCachedTomorrow(base,{...opts,now:now+1}),
        m.readCachedTomorrow({...base,expiresAt:now+10000},{...opts,now:now+1000}),
        m.readCachedTomorrow({...base,source:'other'},opts),
        m.readCachedTomorrow({...base,expiresAt:NaN},opts),
        m.readCachedTomorrow({...base,expiresAt:now+1e9},opts),
        m.readCachedTomorrow(base,{...opts,now:NaN}),
      ]));
    """)
    assert rows[0]["expiresAt"] == rows[0]["fetchedAt"] + 1000
    assert rows[1:5] == [None] * 4
    assert rows[5]["expiresAt"] == rows[5]["fetchedAt"] + 10_800_000
    assert rows[6] is None


def test_partial_success_is_distinct_from_failed_lookup_and_never_borrows_old_fields():
    result = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z'),writes=[];
      const c=m.createRoutineWeatherController({now:()=>now,positionKey:'seoul',writeCache:r=>writes.push(r)});
      const good={...units,hourly:{time:['2026-12-02T19:00'],temperature_2m:[0],weather_code:[0]}};
      const first=c.update({target:c.beginRequest(),forecast:good});
      const failures=[null,{}, {error:true}, {...good,timezone:'UTC'},
        {...units,daily:{time:['2026-12-03'],weather_code:[61]}}]
        .map(forecast=>c.update({target:c.beginRequest(),forecast}));
      const fallback=c.report();
      const partial=c.update({target:c.beginRequest(),forecast:{...units,
        hourly:{time:['2026-12-02T16:00'],precipitation_probability:[0]}}});
      console.log(JSON.stringify({first,failures,fallback,partial,report:c.report(),writes:writes.length}));
    """)
    assert result["first"] is result["partial"] is True
    assert result["failures"] == [False] * 5
    assert result["fallback"]["cached"] is True
    assert result["fallback"]["tomorrow"]["byHour"]["19"] == {"tempC": 0, "weatherCode": 0}
    assert result["report"]["cached"] is False
    assert result["report"]["tomorrow"]["byHour"] == {"16": {"tempC": None, "weatherCode": None}}
    assert result["report"]["tomorrow"]["commute"]["16"] == {"feelsLike": None, "rain": 0}
    assert result["writes"] == 2


def test_new_location_request_cannot_be_cleared_or_overwritten_by_old_response():
    result = run_weather("""
      let now=Date.parse('2026-12-01T10:30:00Z');
      const c=m.createRoutineWeatherController({now:()=>now,positionKey:'a'});
      const forecast={...units,daily:{time:['2026-12-02'],weather_code:[0]}};
      const a=c.beginRequest();c.setPosition('b');const b=c.beginRequest();
      const old=c.update({target:a,forecast,positionKey:'a'});
      c.fail(a);const stillB=c.beginRequest()===b;
      const accepted=c.update({target:b,forecast,positionKey:'b'});
      c.setPosition('a');const otherPosition=c.report();c.setPosition('b');
      const restored=c.report();
      now=Date.parse('2026-12-01T15:00:00Z');const midnight=c.report();
      console.log(JSON.stringify({old,stillB,accepted,otherPosition,restored,midnight}));
    """)
    assert result["old"] is False
    assert result["stillB"] is result["accepted"] is True
    assert result["otherPosition"] is result["midnight"] is None
    assert result["restored"]["positionKey"] == "b"


def test_controller_never_reads_dom_and_works_without_a_document_global():
    result = run_weather("""
      let touched=false;
      const root=new Proxy({}, {get(){touched=true;throw new Error('DOM touched');}});
      const now=Date.parse('2026-12-01T10:30:00Z');
      const c=m.createRoutineWeatherController({root,now:()=>now,positionKey:'seoul'});
      c.refresh();c.setRoutine('after_school');
      c.update({target:c.beginRequest(),forecast:{...units,daily:{time:['2026-12-02'],weather_code:[0]}}});
      c.fail(c.beginRequest());c.destroy();
      const defaultController=m.createRoutineWeatherController();defaultController.destroy();
      console.log(JSON.stringify({touched,renderer:'renderTomorrowForecast' in m,slot:'ensureTomorrowWeatherSlot' in m}));
    """)
    assert result == {"touched": False, "renderer": False, "slot": False}


def test_normalized_cache_update_preserves_new_fields_and_rejects_older_or_wrong_source_results():
    result = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');let writes=0;
      const c=m.createRoutineWeatherController({now:()=>now,positionKey:'seoul',
        writeCache(){writes++;throw new Error('storage unavailable');}});
      const forecast={tomorrow:{date:'2026-12-02',code:0,min:0,max:4,
        byHour:{19:{tempC:0,weatherCode:0}},commute:{9:{feelsLike:0,rain:0}}}};
      const accepted=c.update({forecast,target:c.beginRequest()});
      const wrongSource=c.update({forecast:{...forecast,source:'other'},target:c.beginRequest()});
      const older=c.update({forecast:{tomorrow:{date:'2026-12-02',code:61}},
        fetchedAt:now-1,target:c.beginRequest()});
      console.log(JSON.stringify({accepted,wrongSource,older,writes,report:c.report()}));
    """)
    assert result["accepted"] is True
    assert result["wrongSource"] is result["older"] is False
    assert result["writes"] == 1
    assert result["report"]["tomorrow"]["code"] == 0
    assert result["report"]["tomorrow"]["byHour"]["19"] == {"tempC": 0, "weatherCode": 0}
    assert result["report"]["tomorrow"]["commute"]["9"] == {"feelsLike": 0, "rain": 0}


def test_omitted_units_use_endpoint_defaults_for_each_forecast_and_air_field():
    results = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');
      const p={daily:{time:['2026-12-02'],weather_code:[0],temperature_2m_min:[0],temperature_2m_max:[12]},
        hourly:{time:['2026-12-02T09:00','2026-12-02T16:00','2026-12-02T19:00'],
          temperature_2m:[0,8,4],weather_code:[0,61,3],apparent_temperature:[0,6,2],
          precipitation_probability:[0,100,20],pm10:[0,40,30],pm2_5:[0,20,10]}};
      const variants=[p,{...p,daily_units:{},hourly_units:{}}, {...p,...units}];
      for(const group of ['daily_units','hourly_units']) {
        for(const field of Object.keys(units[group])) {
          const metadata={...units[group]};delete metadata[field];
          variants.push({...p,...units,[group]:metadata});
        }
      }
      console.log(JSON.stringify(variants.map(payload=>({
        forecast:m.normalizeTomorrowForecast(payload,now),air:m.normalizeTomorrowAir(payload,now)}))));
    """)
    expected = {"forecast": {"date": "2026-12-02", "code": 0, "min": 0, "max": 12,
                             "hourly": [0, None, None, None],
                             "byHour": {"9": {"tempC": 0, "weatherCode": 0},
                                        "16": {"tempC": 8, "weatherCode": 61},
                                        "19": {"tempC": 4, "weatherCode": 3}},
                             "commute": {"9": {"feelsLike": 0, "rain": 0},
                                         "16": {"feelsLike": 6, "rain": 100}}},
                "air": {"date": "2026-12-02", "byHour": {
                    "9": {"pm10": 0, "pm25": 0}, "16": {"pm10": 40, "pm25": 20},
                    "19": {"pm10": 30, "pm25": 10}}}}
    assert len(results) == 12
    assert all(result == expected for result in results)


def test_explicit_wrong_units_reject_only_affected_fields_while_missing_units_keep_defaults():
    result = run_weather("""
      const now=Date.parse('2026-12-01T10:30:00Z');
      const p={daily_units:{temperature_2m_max:'°F'},
        hourly_units:{weather_code:'text',precipitation_probability:'mm',pm2_5:'mg/m³'},
        daily:{time:['2026-12-02'],weather_code:[0],temperature_2m_min:[0],temperature_2m_max:[12]},
        hourly:{time:['2026-12-02T09:00'],temperature_2m:[0],weather_code:[0],
          apparent_temperature:[0],precipitation_probability:[0],pm10:[0],pm2_5:[0]}};
      const c=m.createRoutineWeatherController({now:()=>now,positionKey:'seoul'});
      const accepted=c.update({forecast:p,target:c.beginRequest()});
      console.log(JSON.stringify({forecast:c.report()?.tomorrow,accepted,air:m.normalizeTomorrowAir(p,now)}));
    """)
    assert result["accepted"] is True
    forecast = result["forecast"]
    assert (forecast["code"], forecast["min"], forecast["max"]) == (0, 0, None)
    assert forecast["byHour"] == {"9": {"tempC": 0, "weatherCode": None}}
    assert forecast["commute"]["9"] == {"feelsLike": 0, "rain": None}
    assert result["air"]["byHour"] == {"9": {"pm10": 0, "pm25": None}}
