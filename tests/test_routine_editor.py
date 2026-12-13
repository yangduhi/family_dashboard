"""Parent editor contracts against the real reducer and native dialog, with synthetic inputs."""
from pathlib import Path
import base64
import io
import re
import zipfile

import pytest
from playwright.sync_api import expect

from test_after_school_browser import browser_and_url  # noqa: F401
from test_after_school_media import routine_page  # noqa: F401 - shared isolated browser fixture


def setup_editor(page, *, child_mode="morning", day="2026-12-01"):
    page.evaluate("""async ({childMode,day}) => {
      const state = await import('./routine_state.js?release=v43');
      const settings = await import('./routine_settings.js?release=v43');
      window.doc = state.migrateLegacyV1(null,null,null,'2026-12-02');
      window.doc.days[day] ??= state.createDay();
      window.childContext = {routineId:childMode,dateKey:day};
      window.commands = []; window.closeCalls = []; window.mediaChanges = []; window.preview = [];
      window.failNext = null; window.mirrorRetries = 0;
      window.editor = settings.createRoutineSettings({
        getDocument:()=>window.doc, getContext:()=>window.childContext,
        now:()=>new Date('2026-12-02T01:00:00Z'),
        commit:async command=>{
          window.commands.push(command);
          if (window.failNext) {const code=window.failNext; window.failNext=null; throw Object.assign(new Error(code),{code});}
          const result = state.reduceRoutineCommand(window.doc,command,'2026-12-02');
          result.document.revision = window.doc.revision+1;
          window.doc = result.document; return result;
        },
        onClose:(data)=>{window.closeCalls.push(data||null); document.getElementById('parent-dialog').close();},
        onMediaChange:(scope,detail)=>window.mediaChanges.push({scope,detail}),
        onPreviewSound:(kind,context)=>window.preview.push({kind,context}),
        getMirrorStatus:()=>({available:true,paused:true,serverRevision:3,error:'REVISION_CONFLICT'}),
        onRetryMirror:async()=>{window.mirrorRetries++;},
        media:window.testEditorMedia,
      });
      await window.editor.open();
    }""", {"childMode": child_mode, "day": day})


def idle(page):
    page.evaluate("() => window.editor.whenIdle()")


def test_tabs_keyboard_panel_theme_and_child_mode_are_independent(routine_page):
    page = routine_page
    setup_editor(page)
    expect(page.locator('[role="tabpanel"]:visible')).to_have_count(1)
    page.locator('#routine-tab-morning').press('ArrowRight')
    expect(page.locator('#routine-tab-after-school')).to_be_focused()
    expect(page.locator('#routine-panel-after-school')).to_be_visible()
    expect(page.locator('#input-school-label')).to_be_hidden()
    expect(page.locator('#routine-action-target')).to_have_text('대상: 2026-12-02 (서울) · 하원')
    page.locator('[data-theme-choice="pororo"]').click()
    idle(page)
    expect(page.locator('#parent-dialog')).to_have_attribute('data-theme', 'pororo')
    expect(page.locator('html')).to_have_attribute('data-theme', 'babyshark')
    page.locator('#chk-sound').uncheck()
    idle(page)
    page.locator('#chk-reduce-motion').check()
    idle(page)
    page.locator('#routine-tab-after-school').press('Home')
    expect(page.locator('#routine-tab-morning')).to_be_focused()
    expect(page.locator('#parent-dialog')).to_have_attribute('data-theme', 'babyshark')
    expect(page.locator('#input-school-label')).to_be_visible()
    expect(page.locator('#routine-action-target')).to_have_text('대상: 2026-12-01 (서울) · 등원')
    data = page.evaluate('({commands, childContext, doc})')
    assert data['childContext'] == {'routineId': 'morning', 'dateKey': '2026-12-01'}
    assert all(c['type'] != 'selectRoutine' for c in data['commands'])
    assert data['doc']['preferences']['theme'] == 'babyshark'
    assert data['doc']['afterSchoolSettings']['theme'] == 'pororo'
    assert data['doc']['preferences']['soundEnabled'] is True
    assert data['doc']['afterSchoolSettings']['soundEnabled'] is False
    assert data['doc']['afterSchoolSettings']['feedback']['reduceMotion'] is True
    page.locator('#routine-tab-morning').press('End')
    page.locator('#routine-tab-after-school').press('Tab')
    assert page.evaluate("document.getElementById('routine-panel-after-school').contains(document.activeElement)")


def test_record_actions_mode_date_skip_reset_undo_and_feedback(routine_page):
    page = routine_page
    setup_editor(page, child_mode='after_school')
    page.locator('#btn-coat-skip').click()
    idle(page)
    expect(page.locator('#btn-coat-skip')).to_have_text('겉옷 다시 하기')
    page.evaluate("""async () => {
      const s=await import('./routine_state.js?release=v43');
      for (const stepId of ['shoes_away','bag_away','wash_hands']) {
        const r=s.reduceRoutineCommand(doc,{context:childContext,expectedRevision:doc.revision,type:'complete',payload:{stepId}});
        r.document.revision=doc.revision+1; doc=r.document;
      }
      await editor.render();
    }""")
    page.locator('#btn-parent-undo').click()
    idle(page)
    page.locator('#btn-parent-reset').click()
    idle(page)
    result = page.evaluate("({doc,commands})")
    run = result['doc']['days']['2026-12-01']['after_school']
    assert run['finaleClaimed'] is True
    assert set(run['steps'].values()) == {'pending'}
    assert result['commands'][-2]['payload'] == {'expectedStepId': 'wash_hands'}
    assert all(c['context'] == {'routineId': 'after_school', 'dateKey': '2026-12-01'} for c in result['commands'])
    page.locator('[data-preview-sound="final"]').click()
    assert page.evaluate('preview[0].context.routineId') == 'after_school'
    expect(page.locator('#btn-retry-mirror')).to_be_visible()
    page.locator('#btn-retry-mirror').click()
    idle(page)
    assert page.evaluate('mirrorRetries') == 1


def test_failed_save_selection_and_close_callback(routine_page):
    page = routine_page
    setup_editor(page)
    page.locator('#routine-tab-after-school').click()
    page.evaluate("window.failNext='STORAGE_WRITE_FAILED'")
    page.locator('#btn-open-routine').click()
    idle(page)
    expect(page.locator('#parent-dialog')).to_be_visible()
    expect(page.locator('#save-status-note')).to_contain_text('저장하지 못했어요')
    assert page.evaluate('closeCalls.length') == 0
    assert page.evaluate('childContext.routineId') == 'morning'
    page.locator('#btn-open-routine').click()
    idle(page)
    expect(page.locator('#parent-dialog')).not_to_be_visible()
    assert page.evaluate('closeCalls[0]') == {'selectedRoutineId':'after_school','context':{'routineId':'after_school','dateKey':'2026-12-02'}}


def test_late_fixed_file_captures_original_tab_theme_slot_and_conflict(routine_page):
    page = routine_page
    setup_editor(page)
    page.evaluate("""async () => {
      editor.destroy();
      const {createRoutineSettings}=await import('./routine_settings.js?release=v43');
      const {reduceRoutineCommand}=await import('./routine_state.js?release=v43');
      window.releaseFile=null;
      window.editor=createRoutineSettings({getDocument:()=>doc,getContext:()=>childContext,
        now:()=>new Date('2026-12-02T01:00:00Z'),
        readFixedImage:()=>new Promise(resolve=>{window.releaseFile=resolve;}),
        commit:async command=>{commands.push(command);const result=reduceRoutineCommand(doc,command);
          result.document.revision=doc.revision+1;doc=result.document;return result;}});
      await editor.open(); await editor.selectTab('after_school');
    }""")
    page.locator('[data-custom-slot="bag_away"]').set_input_files({'name':'synthetic.png','mimeType':'image/png','buffer':b'synthetic'})
    page.wait_for_function('window.releaseFile !== null')
    page.locator('[data-theme-choice="pororo"]').click()
    idle(page)
    page.evaluate("() => editor.selectTab('morning')")
    page.evaluate("() => releaseFile('data:image/png;base64,AAAA')")
    idle(page)
    assert page.evaluate('doc.afterSchoolImagesByTheme.babyshark.bag_away') == 'data:image/png;base64,AAAA'
    assert page.evaluate('doc.preferences.customImages.step4') is None
    assert page.evaluate('doc.afterSchoolSettings.theme') == 'pororo'
    expect(page.locator('#parent-dialog')).to_have_attribute('data-editor-routine-id', 'morning')
    page.evaluate("() => editor.selectTab('after_school')")
    page.locator('[data-theme-choice="babyshark"]').click()
    idle(page)
    page.evaluate('window.releaseFile=null')
    page.locator('[data-custom-slot="bag_away"]').set_input_files({'name':'synthetic.png','mimeType':'image/png','buffer':b'synthetic'})
    page.wait_for_function('window.releaseFile !== null')
    page.evaluate("doc.afterSchoolImagesByTheme.babyshark.bag_away='data:image/png;base64,CCCC'; releaseFile('data:image/png;base64,BBBB')")
    idle(page)
    expect(page.locator('#save-status-note')).to_contain_text('진행을 새로 불러왔어요')
    assert page.evaluate('doc.afterSchoolImagesByTheme.babyshark.bag_away') == 'data:image/png;base64,CCCC'


def test_release_links_and_unique_editor_ids():
    html = (Path(__file__).resolve().parents[1] / 'web/index.html').read_text(encoding='utf-8')
    assert 'content="v43"' in html
    for link in re.findall(r'(?:src|href)="(\./[^"]+)"', html):
        if link == './manifest.json' or link.startswith('./api/'):
            assert '?' not in link
            continue
        assert 'release=v43' in link, link
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    assert './after_school.css?release=v43' in html
    assert './routine_settings.css?release=v43' in html


def test_sixteen_fixed_slots_real_upload_clear_and_reduced_preview(routine_page):
    page = routine_page
    setup_editor(page, child_mode='after_school', day='2026-12-02')
    png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=')
    for theme in ('babyshark', 'pororo', 'tayo', 'numberblocks', 'numberblocks610', 'carbot'):
        page.locator(f'[data-theme-choice="{theme}"]').click()
        idle(page)
        for step in ('shoes_away', 'outerwear_away', 'bag_away', 'wash_hands'):
            page.locator(f'[data-custom-slot="{step}"]').set_input_files({'name':f'{theme}-{step}.png','mimeType':'image/png','buffer':png})
            page.wait_for_function('([theme,step]) => !!doc.afterSchoolImagesByTheme?.[theme]?.[step]', arg=[theme, step])
            idle(page)
    assert page.evaluate('Object.values(doc.afterSchoolImagesByTheme).flatMap(Object.values).filter(Boolean).length') == 24
    before = page.evaluate('structuredClone(doc.afterSchoolImagesByTheme)')
    page.locator('[data-reset-custom-slot="bag_away"]').click()
    idle(page)
    after = page.evaluate('doc.afterSchoolImagesByTheme')
    before['carbot']['bag_away'] = None
    assert after == before
    page.locator('#chk-reduce-motion').check()
    idle(page)
    expect(page.locator('[data-custom-card="shoes_away"] canvas')).to_have_count(1)
    assert page.evaluate('doc.preferences.customImages.step1') is None


def test_synthetic_parent_layout_in_both_orientations(routine_page, tmp_path):
    page = routine_page
    setup_editor(page)
    for width, height in ((1280,800), (800,1280)):
        page.set_viewport_size({'width':width,'height':height})
        page.evaluate("() => editor.selectTab('after_school')")
        expect(page.locator('[role="tabpanel"]:visible')).to_have_count(1)
        boxes = page.locator('#parent-dialog, .routine-mode-tabs, #parent-dialog .dialog-foot').evaluate_all('nodes=>nodes.map(node=>{const r=node.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height};})')
        for box in boxes:
            assert box['x'] >= 0 and box['right'] <= width
            assert box['y'] >= 0 and box['bottom'] <= height
        page.screenshot(path=str(tmp_path / f'parent-{width}x{height}.png'))
        if width == 1280:
            footer_top = page.locator('#parent-dialog .dialog-foot').bounding_box()['y']
            expect(page.locator('#routine-editor-title')).to_have_text('하원 설정')
            assert page.locator('#btn-open-routine').bounding_box()['y'] < page.locator('#routine-primary-settings').bounding_box()['y']
            for tile in page.locator('.routine-step-tile').all()[:2]:
                assert tile.bounding_box()['y'] < footer_top - 60
                expect(tile.locator('.routine-image-preview')).to_have_count(1)
                expect(tile.locator('[data-custom-slot]')).to_have_count(1)
                expect(tile.locator('[data-pool-step]')).to_have_count(1)
    page.evaluate("document.getElementById('parent-dialog').style.fontSize='200%'")
    assert page.locator('#parent-dialog .dialog-body').evaluate('el => el.scrollWidth <= el.clientWidth+1')


def test_quick_independent_settings_are_serialized_without_losing_fields(routine_page):
    page = routine_page
    setup_editor(page)
    page.evaluate("""() => {
      for (const [id,value] of [['chk-sound',false],['chk-reduce-motion',true],['chk-final-jingle',false]]) {
        const input=document.getElementById(id); input.checked=value; input.dispatchEvent(new Event('change'));
      }
    }""")
    idle(page)
    result = page.evaluate('({doc,commands})')
    assert result['doc']['preferences']['soundEnabled'] is False
    assert result['doc']['feedback'] == {'reduceMotion':True,'finalJingle':False}
    assert [c['expectedRevision'] for c in result['commands']] == [0,1,2]
    assert [c['payload']['preferencesPatch'] for c in result['commands']] == [{'soundEnabled':False},{},{}]
    assert result['doc']['afterSchoolSettings']['soundEnabled'] is True
    assert result['doc']['afterSchoolSettings']['feedback'] == {'reduceMotion':False,'finalJingle':True}


def test_other_tab_revision_is_not_automatically_reapplied(routine_page):
    page = routine_page
    setup_editor(page)
    page.evaluate("""async () => {
      editor.destroy();
      const {createRoutineSettings}=await import('./routine_settings.js?release=v43');
      const {reduceRoutineCommand}=await import('./routine_state.js?release=v43');
      let external=true;
      window.editor=createRoutineSettings({getDocument:()=>doc,getContext:()=>childContext,
        now:()=>new Date('2026-12-02T01:00:00Z'),commit:async command=>{
          commands.push(command);
          if(external){external=false;doc.revision++;doc.preferences.childName='다른 탭';throw Object.assign(new Error('REVISION_CONFLICT'),{code:'REVISION_CONFLICT'});}
          const result=reduceRoutineCommand(doc,command); result.document.revision=doc.revision+1;doc=result.document;return result;
        }});
      await editor.open();
      for(const [id,value] of [['chk-sound',false],['chk-reduce-motion',true]]){
        const input=document.getElementById(id);input.checked=value;input.dispatchEvent(new Event('change'));
      }
    }""")
    idle(page)
    page.evaluate('() => editor.render()')
    expect(page.locator('#save-status-note')).to_contain_text('진행을 새로 불러왔어요')
    result = page.evaluate('({doc,commands})')
    assert result['doc']['preferences']['childName'] == '다른 탭'
    assert result['doc']['preferences']['soundEnabled'] is True
    assert result['doc']['feedback']['reduceMotion'] is False
    assert len(result['commands']) == 2
    assert all(c['expectedRevision'] == 0 for c in result['commands'])


def test_native_pool_counts_reroll_feedback_and_saved_selection(routine_page):
    page = routine_page
    setup_editor(page, day='2026-12-02')
    gif = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
    page.locator('[data-pool-step="step1"]').set_input_files({'name':'one.gif','mimeType':'image/gif','buffer':gif})
    page.wait_for_function("doc.days['2026-12-02'].morning.mediaSelectionByTheme.babyshark?.step1")
    idle(page)
    expect(page.locator('.media-pool-count')).to_have_text(['1개','0개','0개','0개'])
    expect(page.locator('.media-pool-card h4')).to_have_text(['아침 먹기 · 1개','세수·양치 · 0개','옷 입기 · 0개','가방 챙기기 · 0개'])
    page.locator('#btn-reroll-media').click()
    idle(page)
    expect(page.locator('#media-pool-status')).to_contain_text('단계별로 1개만 있어 바꿀 다른 그림이 없습니다')
    page.locator('[data-pool-step="step1"]').set_input_files({'name':'two.gif','mimeType':'image/gif','buffer':gif})
    expect(page.locator('.media-pool-count').first).to_have_text('2개')
    idle(page)
    before = page.evaluate("doc.days['2026-12-02'].morning.mediaSelectionByTheme.babyshark.step1")
    page.locator('#btn-reroll-media').click()
    idle(page)
    assert page.evaluate("doc.days['2026-12-02'].morning.mediaSelectionByTheme.babyshark.step1") != before
    expect(page.locator('#media-pool-status')).to_contain_text('변경 가능 1단계')
    page.evaluate("doc.preferences.customImages.step1='data:image/png;base64,AAAA'")
    page.locator('#btn-reroll-media').click()
    idle(page)
    expect(page.locator('#media-pool-status')).to_contain_text('섹션 6 고정 그림')
    expect(page.locator('#media-pool-status')).to_contain_text('변경 가능 0단계')


def test_r6_native_parent_modal_with_synthetic_app_state(routine_page, tmp_path):
    page = routine_page
    page.unroute('**/app.js?*')
    page.route('**/api/**', lambda route: route.fulfill(status=404, body='{}', content_type='application/json'))
    page.reload()
    expect(page.locator('.step-card')).to_have_count(4)
    page.locator('#parent-lock-btn').press('Enter', delay=3100)
    expect(page.locator('#parent-dialog')).to_be_visible()
    page.locator('#routine-tab-after-school').click()
    expect(page.locator('#routine-editor-title')).to_have_text('하원 설정')
    expect(page.locator('.routine-step-tile')).to_have_count(4)
    page.wait_for_function("[...document.querySelectorAll('.routine-step-tile img')].every(img=>img.complete&&img.naturalWidth>0)")
    expect(page.locator('#dashboard-shell')).to_have_attribute('data-routine-id','morning')
    page.screenshot(path=str(tmp_path / 'r6-parent-1280x800.png'))
    page.set_viewport_size({'width':800,'height':1280})
    page.screenshot(path=str(tmp_path / 'r6-parent-800x1280.png'))
    page.locator('#btn-open-routine').click()
    expect(page.locator('#parent-dialog')).to_be_hidden()
    expect(page.locator('#dashboard-shell')).to_have_attribute('data-routine-id','after_school')


def test_editor_after_midnight_creates_today_without_selecting_child_mode(routine_page):
    page = routine_page
    setup_editor(page, day='2026-12-01')
    page.evaluate("delete doc.days['2026-12-02']")
    page.locator('#routine-tab-after-school').click()
    page.locator('[data-theme-choice="pororo"]').click()
    idle(page)
    page.locator('#btn-coat-skip').click()
    idle(page)
    result = page.evaluate('({doc,childContext,commands})')
    assert result['doc']['days']['2026-12-02']['after_school']['steps']['outerwear_away'] == 'skipped'
    assert result['doc']['days']['2026-12-02']['lastSelectedRoutineId'] == 'morning'
    assert result['childContext'] == {'routineId':'morning','dateKey':'2026-12-01'}
    assert all(c['context'] == {'routineId':'after_school','dateKey':'2026-12-02'} for c in result['commands'])


def test_batch_other_theme_has_scoped_pool_preview_before_opening_child_mode(routine_page):
    page = routine_page
    setup_editor(page, day='2026-12-02')
    page.locator('#routine-tab-after-school').click()
    archive = io.BytesIO()
    gif = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
    with zipfile.ZipFile(archive,'w') as zipped:
        zipped.writestr('pororo/bag_away.gif',gif)
    page.locator('#input-batch-media').set_input_files({'name':'synthetic.zip','mimeType':'application/zip','buffer':archive.getvalue()})
    expect(page.locator('#media-upload-summary')).to_contain_text('뽀로로 1개')
    idle(page)
    page.locator('[data-theme-choice="pororo"]').click()
    idle(page)
    tile = page.locator('[data-custom-card="bag_away"]')
    expect(tile.locator('[data-media-source="pool"]')).to_have_count(1)
    assert page.evaluate("doc.days['2026-12-02'].after_school.mediaSelectionByTheme.pororo.bag_away")
    assert page.evaluate('childContext.routineId') == 'morning'


def test_parent_actionable_targets_at_least_44px_both_modes(routine_page):
    page = routine_page
    setup_editor(page, day='2026-12-02')
    for mode in ('morning','after_school'):
        page.evaluate('(mode) => editor.selectTab(mode)',mode)
        undersized = page.locator('#parent-dialog').evaluate("""dialog => {
          const visible = el => el.checkVisibility() && !el.closest('[hidden],[inert]');
          const controls = [...dialog.querySelectorAll('button:not(:disabled),input:not(:disabled)')].filter(visible);
          return controls.flatMap(el=>{
            const hit = el.matches('[type="checkbox"],[type="file"]') ? el.closest('label') : el;
            const r = hit.getBoundingClientRect();
            return r.width < 44 || r.height < 44 ? [{id:el.id||el.dataset.customSlot||el.dataset.poolStep,width:r.width,height:r.height}] : [];
          });
        }""")
        assert undersized == []


@pytest.mark.parametrize('mime,extension', [('image/gif', 'gif'), ('image/webp', 'webp'),
                                           ('image/svg+xml', 'svg')])
def test_fixed_upload_rejects_undecodable_image_bytes(routine_page, mime, extension):
    assert routine_page.evaluate("""async ({mime,extension}) => {
      const {readRoutineFixedImage}=await import('./routine_settings.js?release=v43');
      try { await readRoutineFixedImage(new File(['not an image'],'bad.'+extension,{type:mime}),'step1');
        return false; } catch { return true; }
    }""", {'mime': mime, 'extension': extension})


def test_late_media_render_cannot_replace_newer_pool_or_leak_urls(routine_page):
    page = routine_page
    page.evaluate("""async () => {
      const media=await import('./routine_media.js?release=v43');
      window.testEditorMedia={...media,loadRoutineMedia:async scope=>{
        const pool=await media.loadRoutineMedia(scope);
        if(window.holdMedia){window.holdMedia=false; await new Promise(resolve=>window.releaseMedia=resolve);}
        return pool;
      }};
      window.createdUrls=[]; window.revokedUrls=[];
      const create=URL.createObjectURL.bind(URL), revoke=URL.revokeObjectURL.bind(URL);
      URL.createObjectURL=blob=>{const url=create(blob); createdUrls.push(url); return url;};
      URL.revokeObjectURL=url=>{revokedUrls.push(url); revoke(url);};
    }""")
    setup_editor(page, day='2026-12-02')
    page.evaluate('() => {window.holdMedia=true; window.oldRender=editor.render();}')
    page.wait_for_function('!!window.releaseMedia')
    page.evaluate("""async () => {
      const media=await import('./routine_media.js?release=v43');
      await media.putRoutineMedia({routineId:'morning',themeId:'babyshark',stepId:'step1',
        items:[{relPath:'one.gif',blob:new Blob(['synthetic'],{type:'image/gif'})}]});
      doc.days['2026-12-02'].morning.mediaSelectionByTheme.babyshark={step1:'babyshark:step1:one.gif'};
      await editor.render(); releaseMedia(); await oldRender;
    }""")
    expect(page.locator('.media-pool-count').first).to_have_text('1개')
    page.evaluate('editor.destroy()')
    assert page.evaluate('createdUrls.length>0 && createdUrls.every(url=>revokedUrls.includes(url))')


def test_partial_import_failure_refreshes_committed_pool_and_can_retry(routine_page):
    page = routine_page
    setup_editor(page, day='2026-12-02')
    gif = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
    page.locator('[data-pool-step="step1"]').set_input_files([
        *[{'name': f'{i}.gif', 'mimeType': 'image/gif', 'buffer': gif} for i in range(4)],
        {'name': 'bad.gif', 'mimeType': 'text/plain', 'buffer': b'bad'},
    ])
    idle(page)
    expect(page.locator('.media-pool-count').first).to_have_text('4개')
    expect(page.locator('#media-pool-status')).to_contain_text('4개 저장')
    expect(page.locator('#save-status-note')).to_contain_text('지원하지 않는 이미지')
    page.locator('[data-pool-step="step1"]').set_input_files(
        {'name': 'retry.gif', 'mimeType': 'image/gif', 'buffer': gif})
    idle(page)
    expect(page.locator('.media-pool-count').first).to_have_text('5개')
    page.locator('#btn-save-close').click()
    expect(page.locator('#parent-dialog')).to_be_hidden()


def test_reduced_preview_bounds_both_canvas_dimensions(routine_page):
    page = routine_page
    setup_editor(page, day='2026-12-02')
    page.evaluate("""async () => {
      const image=document.createElement('canvas'); image.width=1; image.height=2048;
      doc.preferences.customImages.step1=image.toDataURL('image/png');
      doc.feedback.reduceMotion=true;
      await editor.render();
    }""")
    canvas = page.locator('[data-custom-card="step1"] canvas')
    expect(canvas).to_have_count(1)
    dimensions = canvas.evaluate('canvas=>[canvas.width,canvas.height]')
    assert dimensions == [1, 512]
