"""Synthetic browser fixtures exercise real IndexedDB; no private data or operational ledger."""
import io
import base64
import struct
import zipfile

import pytest

from test_after_school_browser import browser_and_url  # noqa: F401

SYNTHETIC_GIF = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')


@pytest.fixture
def routine_page(browser_and_url):
    # Reuse only the process and static server. Each test owns its storage.
    browser, url = browser_and_url
    context = browser.new_context(viewport={"width": 1280, "height": 800}, timezone_id="Asia/Seoul")
    try:
        page = context.new_page()
        page.route("https://**/*", lambda route: route.abort())
        page.route("**/app.js?*", lambda route: route.fulfill(body="", content_type="text/javascript"))
        page.route("**/supplies.js?*", lambda route: route.fulfill(body="", content_type="text/javascript"))
        page.goto(url)
        yield page
    finally:
        context.close()


def test_scoped_media_storage_and_legacy_deletion(routine_page):
    result = routine_page.evaluate("""async () => {
      const m = await import('./routine_media.js?release=v43');
      const old = await import('./media_store.js?release=v43');
      const scope = {routineId:'after_school', themeId:'tayo', stepId:'bag_away'};
      const item = {relPath:'same.gif', blob:new Blob(['synthetic'],{type:'image/gif'})};
      await m.putRoutineMedia({...scope, items:[item]});
      await m.putRoutineMedia({routineId:'morning', themeId:'tayo', stepId:'step4', items:[item]});
      const before = await m.loadRoutineMedia(scope);
      await old.clearMediaByTheme('tayo');
      const after = await m.loadRoutineMedia(scope);
      const morning = await m.loadRoutineMedia({routineId:'morning',themeId:'tayo'});
      await m.putRoutineMedia({...scope, themeId:'pororo',items:[item]});
      await m.clearRoutineMedia(scope);
      const cleared = await m.loadRoutineMedia(scope);
      const other = await m.loadRoutineMedia({...scope,themeId:'pororo'});
      return {before:before.bag_away.length, after:after.bag_away.length,
        morning:morning.step4.length, cleared:cleared.bag_away.length, other:other.bag_away.length,
        id:after.bag_away[0].id, text:await after.bag_away[0].blob.text()};
    }""")
    assert result == {"before": 1, "after": 1, "morning": 0, "cleared": 0, "other": 1,
                      "id": "after_school:tayo:bag_away:same.gif", "text": "synthetic"}


@pytest.mark.parametrize("routine_id", ["morning", "after_school"])
def test_indexed_theme_reads_preserve_ids_order_and_all_buckets(routine_page, routine_id):
    result = routine_page.evaluate("""async routineId => {
      const m = await import('./routine_media.js?release=v43');
      const old = await import('./media_store.js?release=v43');
      const steps = m.routineStepIds(routineId);
      const legacy = routineId === 'morning';
      const db = await (legacy ? old.openMediaDb() : m.openRoutineMediaDb());
      const records = [];
      const expected = {};
      for (const step of steps) {
        expected[step] = [];
        for (const name of ['z.gif', 'a.gif']) {
          const id = legacy ? `legacy / ${step} : ${name}`
            : m.buildRoutineMediaRecordId({routineId,themeId:'tayo',stepId:step,relPath:name});
          records.push({id,routineId,theme:'tayo',step,relPath:name,
            blob:new Blob([`${step}/${name}`],{type:'image/gif'})});
          expected[step].unshift([id, `${step}/${name}`]);
        }
      }
      const base = records[0];
      records.push({...base,id:'other-theme',theme:'pororo'});
      records.push({...base,id:'unknown-step',step:'unknown'});
      if (legacy) {
        records.push({...base,id:'poster-one',relPath:'posters/hidden.png'});
        records.push({...base,id:'poster-two',relPath:'nested/POSTER/hidden.png'});
        for (const key of ['constructor','toString','__proto__']) {
          records.push({...base,id:`bad-theme-${key}`,theme:key});
          records.push({...base,id:`bad-step-${key}`,step:key});
        }
      } else {
        records.push({...base,id:'wrong-original-id'});
        records.push({...base,id:7});
        records.push({...base,id:`after_school:tayo:${steps[0]}:./bad.gif`,relPath:'./bad.gif'});
        records.push({...base,id:'other-routine',routineId:'morning'});
      }
      await new Promise((resolve,reject) => {
        const tx = db.transaction('mediaPool','readwrite');
        records.forEach(record => tx.objectStore('mediaPool').put(record));
        tx.oncomplete = resolve;
        tx.onerror = tx.onabort = () => reject(tx.error);
      });
      db.close();
      const summarize = async buckets => Object.fromEntries(await Promise.all(
        Object.entries(buckets).map(async ([step,items]) => [step,
          await Promise.all(items.map(async item => [item.id,await item.blob.text()]))])));
      // Keep the no-argument legacy API as the compatibility reference.
      const all = legacy ? await old.loadMediaPoolByTheme() : null;
      const allSummary = all ? await summarize(all.tayo) : null;
      const originalStoreGetAll = IDBObjectStore.prototype.getAll;
      const originalIndexGetAll = IDBIndex.prototype.getAll;
      const queries = [];
      IDBObjectStore.prototype.getAll = function () { throw new Error('full store.getAll forbidden'); };
      IDBIndex.prototype.getAll = function (range) {
        const key = (theme,step,routine=routineId) => legacy ? [theme,step] : [routine,theme,step];
        queries.push({index:this.name,
          themes:['tayo','babyshark'].filter(theme => steps.some(step => range.includes(key(theme,step)))),
          otherTheme:steps.some(step => range.includes(key('pororo',step))),
          otherRoutine:!legacy && steps.some(step => range.includes(key('tayo',step,'morning')))});
        return originalIndexGetAll.apply(this,arguments);
      };
      try {
        const scope = {routineId,themeId:'tayo'};
        const full = await summarize(await m.loadRoutineMedia(scope));
        const withStep = await summarize(await m.loadRoutineMedia({...scope,stepId:steps[0]}));
        const empty = await summarize(await m.loadRoutineMedia({...scope,themeId:'babyshark'}));
        return {steps,expected,full,withStep,empty,queries,allSummary,
          allThemes:all && Object.keys(all), allSteps:all && Object.values(all).map(Object.keys),
          otherCount:all && all.pororo[steps[0]].length};
      } finally {
        IDBObjectStore.prototype.getAll = originalStoreGetAll;
        IDBIndex.prototype.getAll = originalIndexGetAll;
      }
    }""", routine_id)
    assert result["full"] == result["withStep"] == result["expected"]
    assert result["empty"] == {step: [] for step in result["steps"]}
    assert len(result["steps"]) == 4
    assert result["queries"]
    assert {theme for query in result["queries"] for theme in query["themes"]} == {"tayo", "babyshark"}
    for query in result["queries"]:
        assert query["index"] == ("byThemeStep" if routine_id == "morning" else "byRoutineThemeStep")
        assert len(query["themes"]) == 1
        assert query["otherTheme"] is query["otherRoutine"] is False
    if routine_id == "morning":
        assert result["allSummary"] == result["expected"]
        assert result["allThemes"] == ["babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot"]
        assert result["allSteps"] == [result["steps"]] * 6
        assert result["otherCount"] == 1


def test_strict_media_scopes_and_zip_classification(routine_page):
    result = routine_page.evaluate("""async () => {
      const m = await import('./routine_media.js?release=v43');
      const scope = {routineId:'after_school',themeId:'tayo',stepId:'bag_away'};
      const invalid = [];
      for (const bad of [{routineId:'night'}, {themeId:'other'}, {stepId:'step4'}]) {
        try { await m.clearRoutineMedia({...scope,...bad}); invalid.push(false); }
        catch { invalid.push(true); }
      }
      for (const bad of [
        {theme:'pororo',relPath:'x.gif',blob:new Blob(['x'],{type:'image/gif'})},
        {id:'morning:tayo:bag_away:x.gif',relPath:'x.gif',blob:new Blob(['x'],{type:'image/gif'})},
        {relPath:'../x.gif',blob:new Blob(['x'],{type:'image/gif'})},
      ]) {
        try { await m.putRoutineMedia({...scope,items:[bad]}); invalid.push(false); }
        catch { invalid.push(true); }
      }
      return {invalid,
        one:m.classifyRoutineMediaPath('pororo/bag_away.gif',scope),
        korean:m.classifyRoutineMediaPath('타요/신발.gif',{...scope,themeId:'pororo'}),
        nb610_id:m.classifyRoutineMediaPath('numberblocks610/shoes_away.gif',scope),
        nb610_ko:m.classifyRoutineMediaPath('넘버블록스 6~10/신발.gif',scope),
        nb610_us:m.classifyRoutineMediaPath('numberblocks_6_10/bag_away.gif',scope),
        nb15_ko:m.classifyRoutineMediaPath('넘버블록스 1~5/신발.gif',{...scope,themeId:'numberblocks610'}),
        nb_generic_610:m.classifyRoutineMediaPath('numberblocks/bag_away.gif',{...scope,themeId:'numberblocks610'}),
        nb_generic_other:m.classifyRoutineMediaPath('numberblocks/bag_away.gif',{...scope,themeId:'pororo'}),
        nb_conflict:m.classifyRoutineMediaPath('numberblocks_1_5/numberblocks_6_10/bag_away.gif',scope),
        nb_tayo_conflict:m.classifyRoutineMediaPath('tayo/numberblocks610/bag_away.gif',scope),
        carbot_id:m.classifyRoutineMediaPath('carbot/shoes_away.gif',scope),
        carbot_ko:m.classifyRoutineMediaPath('헬로카봇/신발.png',scope),
        carbot_short_ko:m.classifyRoutineMediaPath('카봇/가방.gif',scope),
        carbot_conflict:m.classifyRoutineMediaPath('carbot/tayo/bag_away.gif',scope),
        ambiguous:m.classifyRoutineMediaPath('bag_away/wash_hands.gif',scope),
        twoThemes:m.classifyRoutineMediaPath('tayo/pororo/bag_away.gif',scope),
        unknown:m.classifyRoutineMediaPath('unknown.gif',scope)};
    }""")
    assert all(result["invalid"])
    assert result["one"]["theme"] == "pororo"
    assert result["one"]["step"] == "bag_away"
    assert result['korean']['theme'] == 'tayo'
    assert result['korean']['step'] == 'shoes_away'
    assert result["nb610_id"]["theme"] == "numberblocks610"
    assert result["nb610_id"]["step"] == "shoes_away"
    assert result["nb610_ko"]["theme"] == "numberblocks610"
    assert result["nb610_ko"]["step"] == "shoes_away"
    assert result["nb610_us"]["theme"] == "numberblocks610"
    assert result["nb610_us"]["step"] == "bag_away"
    assert result["nb15_ko"]["theme"] == "numberblocks"
    assert result["nb15_ko"]["step"] == "shoes_away"
    assert result["nb_generic_610"]["theme"] == "numberblocks610"
    assert result["nb_generic_other"]["theme"] == "numberblocks"
    assert result["nb_conflict"] is result["nb_tayo_conflict"] is None
    assert result["carbot_id"]["theme"] == "carbot"
    assert result["carbot_id"]["step"] == "shoes_away"
    assert result["carbot_ko"]["theme"] == "carbot"
    assert result["carbot_ko"]["step"] == "shoes_away"
    assert result["carbot_short_ko"]["theme"] == "carbot"
    assert result["carbot_short_ko"]["step"] == "bag_away"
    assert result["carbot_conflict"] is None
    assert result["ambiguous"] is result["twoThemes"] is result["unknown"] is None


def test_all_theme_slots_sources_reroll_and_deleted_selection_fallback(routine_page):
    result = routine_page.evaluate("""async () => {
      const m = await import('./routine_media.js?release=v43');
      const themes = ['babyshark','pororo','tayo','numberblocks','numberblocks610','carbot'];
      const document = {preferences:{customImages:{}}, afterSchoolImages:{}, afterSchoolImagesByTheme:{}};
      const results = [];
      for (const themeId of themes) {
        document.afterSchoolImagesByTheme[themeId] = {};
        for (const stepId of m.AFTER_SCHOOL_STEP_IDS) {
          const scope = {routineId:'after_school',themeId,stepId};
          document.afterSchoolImages[stepId] = 'common';
          document.afterSchoolImagesByTheme[themeId][stepId] = themeId+stepId;
          await m.putRoutineMedia({...scope, items:[{relPath:'one.gif',blob:new Blob(['1'],{type:'image/gif'})},
            {relPath:'two.gif',blob:new Blob(['2'],{type:'image/gif'})}]});
          const pool = await m.loadRoutineMedia(scope);
          const chosen = m.selectRoutineMedia({...scope,pool,rng:()=>0});
          const rerolled = m.selectRoutineMedia({...scope,pool,previous:chosen,rng:()=>0});
          const resolve = () => m.resolveRoutineStepMedia({...scope,document,pool:pool[stepId],selectedId:chosen[stepId],
            defaultUrl:'default',createObjectURL:()=> 'blob:synthetic'});
          const first = resolve();
          document.afterSchoolImagesByTheme[themeId][stepId] = null;
          const common = resolve();
          const missing = m.resolveRoutineStepMedia({...scope,document,pool:[],selectedId:chosen[stepId],defaultUrl:'default'});
          document.afterSchoolImages[stepId] = null;
          const empty = m.resolveRoutineStepMedia({...scope,document,pool:[],selectedId:chosen[stepId],defaultUrl:'default'});
          results.push({themeId,first:first.source,common:common.source,missing:missing.source,empty:empty.source,
            changed:chosen[stepId]!==rerolled[stepId]});
        }
      }
      return results;
    }""")
    assert len(result) == 24
    for slot in result:
        pool_first = slot["themeId"] in ("tayo", "numberblocks", "numberblocks610", "carbot")
        assert slot["first"] == ("pool" if pool_first else "theme-fixed")
        assert slot["common"] == ("pool" if pool_first else "common-fixed")
        assert slot["missing"] == "common-fixed"
        assert slot["empty"] == "default"
        assert slot["changed"]


def test_zip_import_reports_unclassified_and_keeps_other_modes(routine_page):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_STORED) as zipped:
        zipped.writestr('tayo/shoes_away.gif', SYNTHETIC_GIF + b'synthetic-one')
        zipped.writestr('pororo/bag_away.gif', SYNTHETIC_GIF + b'synthetic-two')
        zipped.writestr('bag_away/wash_hands.gif', b'ambiguous')
        zipped.writestr('unknown.gif', b'unknown')
    result = routine_page.evaluate("""async bytes => {
      const m = await import('./routine_media.js?release=v43');
      const result = await m.importRoutineMedia({routineId:'after_school',themeId:'babyshark',
        files:[new File([new Uint8Array(bytes)],'synthetic.zip',{type:'application/zip'})]});
      const tayo=await m.loadRoutineMedia({routineId:'after_school',themeId:'tayo'});
      const pororo=await m.loadRoutineMedia({routineId:'after_school',themeId:'pororo'});
      const morning=await m.loadRoutineMedia({routineId:'morning',themeId:'tayo'});
      return {...result, tayo:tayo.shoes_away.length, pororo:pororo.bag_away.length, morning:morning.step1.length};
    }""", list(archive.getvalue()))
    assert result == {'saved': 2, 'unclassified': 2, 'tayo': 1, 'pororo': 1, 'morning': 0,
                      'byTheme': {'babyshark':0,'pororo':1,'tayo':1,'numberblocks':0,'numberblocks610':0,'carbot':0}}


def test_streaming_zip_import_skips_unclassified_and_flushes_in_batches(routine_page):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_STORED) as zipped:
        zipped.writestr('after_school/numberblocks610/shoes_away/s1.gif', SYNTHETIC_GIF + b'GIF89a-1')
        zipped.writestr('posters/skip.png', b'GOODDATA123')
        zipped.writestr('after_school/numberblocks610/outerwear_away/s2.gif', SYNTHETIC_GIF + b'GIF89a-2')
        zipped.writestr('README.md', b'ignored text')
        zipped.writestr('after_school/numberblocks610/bag_away/s3.gif', SYNTHETIC_GIF + b'GIF89a-3')
        zipped.writestr('after_school/numberblocks610/wash_hands/s4.gif', SYNTHETIC_GIF + b'GIF89a-4')
        zipped.writestr('after_school/numberblocks610/shoes_away/s5.gif', SYNTHETIC_GIF + b'GIF89a-5')
    # Corrupt the unclassified poster payload so reading it would fail CRC-32 if pre-filter failed.
    raw_zip = bytearray(archive.getvalue().replace(b'GOODDATA123', b'CORRUPTDATA'))
    result = routine_page.evaluate("""async bytes => {
      const m = await import('./routine_media.js?release=v43');
      const progress = [];
      const result = await m.importRoutineMedia({
        routineId: 'after_school',
        themeId: 'babyshark',
        files: [new File([new Uint8Array(bytes)], 'stream.zip', {type: 'application/zip'})],
        batchMaxItems: 2,
        onProgress: (p) => progress.push(p.saved),
      });
      const pool = await m.loadRoutineMedia({routineId: 'after_school', themeId: 'numberblocks610'});
      const texts = {};
      for (const [step, items] of Object.entries(pool)) {
        texts[step] = await Promise.all(items.map(async i => [i.displayName, await i.blob.slice(-8).text()]));
      }
      return {result, progress, texts};
    }""", list(raw_zip))
    assert result['result'] == {
        'saved': 5,
        'unclassified': 2,
        'byTheme': {'babyshark': 0, 'pororo': 0, 'tayo': 0, 'numberblocks': 0, 'numberblocks610': 5, 'carbot': 0},
    }
    assert result['progress'] == [2, 4, 5]
    assert sorted(result['texts']['shoes_away']) == [['s1.gif', 'GIF89a-1'], ['s5.gif', 'GIF89a-5']]
    assert result['texts']['outerwear_away'] == [['s2.gif', 'GIF89a-2']]
    assert result['texts']['bag_away'] == [['s3.gif', 'GIF89a-3']]
    assert result['texts']['wash_hands'] == [['s4.gif', 'GIF89a-4']]


@pytest.mark.parametrize('field', ['method', 'flags', 'name', 'crc', 'size', 'directory_count'])
def test_zip_rejects_inconsistent_headers(routine_page, field):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as zipped:
        zipped.writestr('bag_away.gif', b'synthetic-image')
    raw = bytearray(archive.getvalue())
    if field == 'method':
        struct.pack_into('<H', raw, 8, 8)
    elif field == 'flags':
        struct.pack_into('<H', raw, 6, 1)
    elif field == 'name':
        raw[30] = ord('x')
    elif field == 'crc':
        struct.pack_into('<I', raw, 14, 0)
    elif field == 'size':
        struct.pack_into('<I', raw, 22, 1)
    else:
        struct.pack_into('<HH', raw, len(raw) - 14, 0, 0)
    result = routine_page.evaluate("""async bytes => {
      const {parseZipEntries} = await import('./media_store.js?release=v43');
      try { for await (const entry of parseZipEntries(new Uint8Array(bytes))) {} return false; }
      catch { return true; }
    }""", list(raw))
    assert result, field


def test_deflate_overflow_cancels_before_consuming_full_output(routine_page):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr('bag_away.gif', b'x' * 1_048_576)
    raw = bytearray(archive.getvalue())
    central = raw.index(b'PK\x01\x02')
    struct.pack_into('<I', raw, 22, 1)
    struct.pack_into('<I', raw, central + 24, 1)
    result = routine_page.evaluate("""async bytes => {
      const {parseZipEntries} = await import('./media_store.js?release=v43');
      const originalRead = ReadableStreamDefaultReader.prototype.read;
      const originalCancel = ReadableStreamDefaultReader.prototype.cancel;
      let outputBytes=0, cancels=0, rejected=false;
      ReadableStreamDefaultReader.prototype.read = async function () {
        const result = await originalRead.apply(this,arguments);
        outputBytes += result.value?.byteLength || 0;
        return result;
      };
      ReadableStreamDefaultReader.prototype.cancel = function () {
        cancels++; return originalCancel.apply(this,arguments);
      };
      try { for await (const entry of parseZipEntries(new Uint8Array(bytes))) {} }
      catch { rejected=true; }
      finally {
        ReadableStreamDefaultReader.prototype.read=originalRead;
        ReadableStreamDefaultReader.prototype.cancel=originalCancel;
      }
      return {rejected,outputBytes,cancels};
    }""", list(raw))
    assert result['rejected']
    assert result['cancels'] == 1, result
    assert result['outputBytes'] < 1_048_576, result


@pytest.mark.parametrize('routine_id', ['morning', 'after_school'])
def test_synchronous_media_write_failure_aborts_entire_batch(routine_page, routine_id):
    result = routine_page.evaluate("""async routineId => {
      const m=await import('./routine_media.js?release=v43');
      const scope={routineId,themeId:'tayo',stepId:m.routineStepIds(routineId)[0]};
      const put=IDBObjectStore.prototype.put;
      let calls=0, rejected=false;
      IDBObjectStore.prototype.put=function () {
        if (++calls===2) throw new DOMException('synthetic clone failure','DataCloneError');
        return put.apply(this,arguments);
      };
      try { await m.putRoutineMedia({...scope,items:['one','two'].map(name=>({relPath:name+'.gif',
        blob:new Blob([name],{type:'image/gif'})}))}); }
      catch { rejected=true; }
      finally { IDBObjectStore.prototype.put=put; }
      const pool=await m.loadRoutineMedia(scope);
      return {rejected,count:pool[scope.stepId].length};
    }""", routine_id)
    assert result == {'rejected': True, 'count': 0}


def test_import_failure_reports_committed_groups_and_retry_preserves_other_themes(routine_page):
    result = routine_page.evaluate("""async bytes => {
      const m=await import('./routine_media.js?release=v43');
      const scope={routineId:'after_school',themeId:'babyshark'};
      let receipt;
      try { await m.importRoutineMedia({...scope,batchMaxItems:1,files:[
        new File([new Uint8Array(bytes),'one'],'tayo/bag_away.gif',{type:'image/gif'}),
        new File(['bad'],'pororo/shoes_away.gif',{type:'text/plain'})]}); }
      catch(error) { receipt=error.importResult; }
      const before=await m.loadRoutineMedia({...scope,themeId:'tayo'});
      const retried=await m.importRoutineMedia({...scope,files:[
        new File([new Uint8Array(bytes),'two'],'pororo/shoes_away.gif',{type:'image/gif'})]});
      const after=await m.loadRoutineMedia({...scope,themeId:'tayo'});
      return {receipt,before:await before.bag_away[0].blob.slice(-3).text(),
        after:await after.bag_away[0].blob.slice(-3).text(),retried:retried.saved};
    }""", list(SYNTHETIC_GIF))
    assert result.get('receipt') == {'saved': 1, 'unclassified': 0, 'byTheme': {
        'babyshark': 0, 'pororo': 0, 'tayo': 1, 'numberblocks': 0, 'numberblocks610': 0, 'carbot': 0}}
    assert result['before'] == result['after'] == 'one'
    assert result['retried'] == 1


@pytest.mark.parametrize('routine_id', ['morning', 'after_school'])
def test_scoped_delete_visits_only_target_records_and_preserves_six_themes(routine_page, routine_id):
    result = routine_page.evaluate("""async routineId => {
      const m=await import('./routine_media.js?release=v43');
      const themes=['babyshark','pororo','tayo','numberblocks','numberblocks610','carbot'];
      for (const routine of ['morning','after_school']) for (const themeId of themes)
        for (const stepId of m.routineStepIds(routine)) await m.putRoutineMedia({
          routineId:routine,themeId,stepId,items:['one','two'].map(name=>({
            relPath:name+'.gif',blob:new Blob([themeId+name],{type:'image/gif'})}))});
      let visits=0;
      const restorers=[];
      for (const prototype of [IDBObjectStore.prototype,IDBIndex.prototype]) {
        const original=prototype.openCursor;
        prototype.openCursor=function () {
          const request=original.apply(this,arguments);
          request.addEventListener('success',()=>{if(request.result) visits++;});
          return request;
        };
        restorers.push(()=>prototype.openCursor=original);
      }
      try { await m.clearRoutineMedia({routineId,themeId:'tayo'}); }
      finally { restorers.forEach(restore=>restore()); }
      const counts=[];
      for (const routine of ['morning','after_school']) for (const themeId of themes) {
        const pool=await m.loadRoutineMedia({routineId:routine,themeId});
        counts.push(Object.values(pool).flat().length);
      }
      return {visits,counts};
    }""", routine_id)
    assert result['visits'] == 8, result
    expected = [8] * 12
    expected[2 if routine_id == 'morning' else 8] = 0
    assert result['counts'] == expected


@pytest.mark.parametrize('routine_id', ['morning', 'after_school'])
def test_blocked_media_database_closes_late_connection(routine_page, routine_id):
    result = routine_page.evaluate("""async routineId => {
      const m=await import('./routine_media.js?release=v43');
      const old=await import('./media_store.js?release=v43');
      const descriptor=Object.getOwnPropertyDescriptor(globalThis,'indexedDB');
      let closes=0, rejected=false;
      const request={result:{close:()=>closes++}};
      Object.defineProperty(globalThis,'indexedDB',{configurable:true,value:{open:()=>request}});
      try {
        const pending=(routineId==='morning'?old.openMediaDb():m.openRoutineMediaDb());
        request.onblocked?.(); request.onsuccess();
        try { await pending; } catch { rejected=true; }
      } finally { Object.defineProperty(globalThis,'indexedDB',descriptor); }
      return {rejected,closes};
    }""", routine_id)
    assert result == {'rejected': True, 'closes': 1}


@pytest.mark.parametrize('kind', ['empty', 'oversize', 'corrupt', 'wrong_mime'])
def test_regular_import_rejects_invalid_images_without_writes_or_url_leaks(routine_page, kind):
    result = routine_page.evaluate("""async kind => {
      const m=await import('./routine_media.js?release=v43');
      const scope={routineId:'after_school',themeId:'tayo',stepId:'bag_away'};
      const created=[], revoked=[];
      const create=URL.createObjectURL.bind(URL), revoke=URL.revokeObjectURL.bind(URL);
      URL.createObjectURL=blob=>{const url=create(blob);created.push(url);return url;};
      URL.revokeObjectURL=url=>{revoked.push(url);revoke(url);};
      let rejected=false;
      try { await m.importRoutineMedia({...scope,files:[new File([
        kind==='oversize'?new Uint8Array(52_428_801):kind==='empty'?'':'broken image'],
        'bad.gif',{type:kind==='wrong_mime'?'text/plain':'image/gif'})]}); }
      catch { rejected=true; }
      finally { URL.createObjectURL=create; URL.revokeObjectURL=revoke; }
      const pool=await m.loadRoutineMedia(scope);
      return {rejected,count:pool.bag_away.length,leaks:created.filter(url=>!revoked.includes(url)).length};
    }""", kind)
    assert result == {'rejected': True, 'count': 0, 'leaks': 0}
