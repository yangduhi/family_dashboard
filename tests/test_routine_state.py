"""Pure ES module contracts. All inputs are synthetic; no app runtime or private state."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
PRELUDE = """
import assert from 'node:assert/strict';
import {getRoutine, AFTER_SCHOOL_STEP_IDS, MORNING_STEP_IDS, THEME_IDS} from './web/routines.js?release=v27';
import {seoulDateKey, isValidDateKey, getRunView, reduceRoutineCommand, migrateLegacyV1,
  validateStateV2, getRoutineSettings, emptyEffects} from './web/routine_state.js?release=v27';
const today = '2026-12-02';
const context = {dateKey:today, routineId:'after_school'};
let doc = migrateLegacyV1(null, null, null, today);
function command(type, payload = {}, ctx = context) {
  const before = structuredClone(doc);
  const result = reduceRoutineCommand(doc, {context:ctx, expectedRevision:doc.revision, type, payload});
  assert.deepEqual(doc, before, 'the pure reducer must not mutate input');
  assert.equal(result.document.revision, doc.revision, 'the store owns the revision increment');
  doc = result.document;
  doc.revision += 1;
  return result;
}
const update = (preferencesPatch={}, feedbackPatch={}, afterSchoolImagesPatch={}) =>
  ({preferencesPatch, feedbackPatch, afterSchoolImagesPatch});
function reject(type, payload={}, ctx=context) {
  const before = structuredClone(doc);
  assert.throws(() => command(type, payload, ctx), e => e.code === 'INVALID_COMMAND');
  assert.deepEqual(doc, before);
}
function skippedFinish() {
  command('setCoatSkipped', {skipped:true});
  command('complete', {stepId:'shoes_away'});
  command('complete', {stepId:'bag_away'});
  return command('complete', {stepId:'wash_hands'});
}
"""


def run_node(script: str) -> str:
    node = shutil.which("node")
    assert node, "Node.js is required for the pure state contract"
    result = subprocess.run(
        [node, "--input-type=module", "-"], input=PRELUDE + script, text=True,
        encoding="utf-8", cwd=ROOT, capture_output=True, timeout=25,
        env={**os.environ, "TZ": "UTC"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


@pytest.mark.parametrize("script", [
    """
    assert.equal(seoulDateKey(new Date('2026-12-01T14:59:59.999Z')), '2026-12-01');
    assert.equal(seoulDateKey(new Date('2026-12-01T15:00:00Z')), today);
    assert.equal(seoulDateKey(new Date('2026-12-31T15:00:00Z')), '2027-01-01');
    assert.equal(isValidDateKey('2024-02-29'), true);
    for (const date of ['2026-02-29','2026-04-31','2026-13-01','2026-00-01','2026-12-00','2026-1-01','0000-01-01']) {
      assert.equal(isValidDateKey(date), false);
    }
    assert.throws(() => seoulDateKey(new Date(NaN)), e => e.code === 'INVALID_COMMAND');
    for (const invalid of [null, true, {}, '', ' ']) {
      assert.throws(() => seoulDateKey(invalid), e => e.code === 'INVALID_COMMAND');
    }
    assert.deepEqual(getRoutine('after_school').steps.map(s=>s.shortTitle), ['신발 정리','겉옷 정리','가방 정리','손 씻기']);
    assert.equal(getRoutine('after_school').goalKind, undefined);
    assert.equal(getRoutine('morning').steps.length, 4);
    assert.throws(() => getRoutine('__proto__'), e => e.code === 'INVALID_COMMAND');
    """,
    """
    reject('complete', {stepId:'bag_away'});
    reject('complete', {stepId:'step1'});
    reject('complete', {stepId:'shoes_away', extra:true});
    reject('setCoatSkipped', {skipped:1});
    reject('setCoatSkipped', {skipped:true, stepId:'bag_away'});
    reject('setCoatSkipped', {skipped:true}, {dateKey:today,routineId:'morning'});
    reject('undo', {expectedStepId:null});
    reject('resetRoutine', {force:true});
    reject('unknown');
    reject('selectRoutine', {}, {dateKey:'2026-02-30',routineId:'morning'});
    reject('selectRoutine', {}, {dateKey:today,routineId:'__proto__'});
    command('complete', {stepId:'shoes_away'});
    reject('complete', {stepId:'shoes_away'});
    assert.equal(getRunView(doc,context).activeStepId, 'outerwear_away');
    """,
    """
    const effects = skippedFinish().effects;
    assert.deepEqual(effects.completionStepIds, ['shoes_away','bag_away','wash_hands']);
    assert.equal(effects.playFinale, true);
    assert.deepEqual(getRunView(doc,context), {activeStepId:null,lastDoneStepId:'wash_hands',doneCount:3,skippedCount:1,isComplete:true});
    command('setCoatSkipped', {skipped:false});
    assert.equal(getRunView(doc,context).activeStepId, 'outerwear_away');
    const replay = command('complete', {stepId:'outerwear_away'}).effects;
    assert.deepEqual(replay.completionStepIds, AFTER_SCHOOL_STEP_IDS);
    assert.equal(replay.playFinale, false);
    assert.equal(getRunView(doc,context).lastDoneStepId, 'outerwear_away');
    reject('undo', {expectedStepId:'wash_hands'});
    command('undo', {expectedStepId:'outerwear_away'});
    assert.equal(doc.days[today].after_school.steps.wash_hands, 'done');
    assert.equal(getRunView(doc,context).activeStepId, 'outerwear_away');
    """,
    """
    skippedFinish();
    command('setCoatSkipped', {skipped:false});
    command('undo', {expectedStepId:'wash_hands'});
    const view = getRunView(doc,context);
    assert.equal(view.activeStepId, 'outerwear_away');
    assert.equal(view.lastDoneStepId, 'bag_away');
    assert.equal(doc.days[today].after_school.steps.wash_hands, 'pending');
    assert.equal(doc.days[today].after_school.finaleClaimed, true);
    """,
    """
    const morning = {dateKey:today,routineId:'morning'};
    command('complete',{stepId:'step1'},morning);
    const originalMorning = structuredClone(doc.days[today].morning);
    skippedFinish();
    const settings = structuredClone(doc.preferences);
    command('setMediaSelection',{themeId:'tayo',selection:{shoes_away:'after_school:tayo:shoes_away:test.gif'}});
    command('resetRoutine');
    assert.deepEqual(doc.preferences,settings);
    assert.deepEqual(doc.days[today].morning,originalMorning);
    assert.deepEqual(doc.days[today].after_school.doneOrder,[]);
    assert.equal(doc.days[today].after_school.finaleClaimed,true);
    assert.equal(doc.days[today].after_school.mediaSelectionByTheme.tayo.shoes_away,'after_school:tayo:shoes_away:test.gif');
    assert.deepEqual(getRunView(doc,context), {activeStepId:'shoes_away',lastDoneStepId:null,doneCount:0,skippedCount:0,isComplete:false});
    """,
    """
    for (const damage of [
      d=>d.days[today].after_school.doneOrder.push('shoes_away'),
      d=>d.days[today].after_school.steps.bag_away='skipped',
      d=>d.days[today].after_school.steps.unknown='pending',
      d=>d.days[today].morning.steps.step1=true,
      d=>d.days['2026-02-30']=d.days[today],
      d=>d.revision=Number.MAX_SAFE_INTEGER+1,
      d=>d.revision=-1,
      d=>d.afterSchoolSettings=null,
      d=>d.preferences.soundEnabled=1,
      d=>d.preferences.departureTime='24:00',
      d=>d.preferences.location.lat=NaN,
      d=>d.preferences.customImages.unknown=null,
      d=>d.supplies={},
      d=>d.afterSchoolImages.unknown=null,
      d=>d.afterSchoolImagesByTheme={unknown:{}},
      d=>d.days[today].after_school.mediaSelectionByTheme={tayo:{bag_away:'blob:bad'}},
      d=>d.days[today].morning.mediaSelectionByTheme={pororo:{step1:'DATA:image/png,xxx'}},
    ]) {
      const invalid=structuredClone(doc); damage(invalid);
      assert.throws(()=>validateStateV2(invalid),e=>e.code==='INVALID_STORED_STATE');
    }
    const invalid=structuredClone(doc);
    invalid.days[today].morning.steps.step1='done';
    invalid.days[today].morning.doneOrder=['step1','step1'];
    assert.throws(()=>validateStateV2(invalid),e=>e.code==='INVALID_STORED_STATE');
    """,
    """
    const raw={theme:'pororo',childName:'테스트',schoolLabel:'유치원',departureTime:'09:10',prepStartTime:'08:10',
      soundEnabled:false,ttsEnabled:false,customImages:{step1:'data:image/png;base64,AAAA',stamp_tayo:'data:image/png;base64,BBBB'},
      lastStampedDate:'2026-11-30',stepsCompleted:[true,false,true,false]};
    const original=structuredClone(raw);
    const migrated=migrateLegacyV1(JSON.stringify(raw),'{"finalJingle":false,"reduceMotion":true}','2026-11-29',today);
    assert.deepEqual(raw,original);
    assert.equal(migrated.legacyV1Imported,true);
    assert.equal(migrated.preferences.childName,'테스트');
    assert.equal(migrated.preferences.theme,'pororo');
    assert.deepEqual(migrated.days['2026-11-30'].morning.doneOrder,['step1','step3']);
    assert.equal(migrated.days['2026-11-29'].morning.finaleClaimed,true);
    assert.deepEqual(migrated.days[today].morning.doneOrder,[]);
    assert.deepEqual(migrated.days[today].after_school.doneOrder,[]);
    assert.deepEqual(migrated.feedback,{finalJingle:false,reduceMotion:true});
    assert.equal(migrated.afterSchoolSettings.customImages.step1,undefined);
    assert.equal(migrated.afterSchoolSettings.customImages.stamp_tayo,raw.customImages.stamp_tayo);
    assert.equal(migrated.preferences.stepsCompleted,undefined);
    """,
    """
    const migrated=migrateLegacyV1({lastStampedDate:'2026-02-30',stepsCompleted:[true,true,true,true],theme:'tayo'},null,'2026-02-31',today);
    assert.deepEqual(Object.keys(migrated.days),[today]);
    assert.deepEqual(migrated.days[today].morning.doneOrder,[]);
    assert.equal(migrated.preferences.theme,'tayo');
    const mixed=migrateLegacyV1({lastStampedDate:today,stepsCompleted:[true,1,'true',false]},null,null,today);
    assert.deepEqual(mixed.days[today].morning.doneOrder,['step1']);
    assert.deepEqual(migrateLegacyV1('{broken',null,null,today).days[today].morning.doneOrder,[]);
    const defaults=migrateLegacyV1(null,null,null,today,{childName:'기본이',schoolLabel:'유치원'});
    assert.equal(defaults.preferences.childName,'기본이');
    assert.equal(defaults.afterSchoolSettings.childName,'기본이');
    """,
    """
    delete doc.afterSchoolSettings;
    const old=structuredClone(doc);
    command('updatePreferences',update({theme:'tayo',soundEnabled:false,customImages:{mascot:null}}),{dateKey:today,routineId:'morning'});
    assert.equal(doc.preferences.theme,'tayo');
    assert.equal(doc.afterSchoolSettings.theme,old.preferences.theme);
    assert.equal(doc.afterSchoolSettings.soundEnabled,old.preferences.soundEnabled);
    command('updatePreferences',update({theme:'pororo',soundEnabled:false}, {reduceMotion:true}));
    assert.equal(doc.preferences.theme,'tayo');
    assert.equal(doc.feedback.reduceMotion,false);
    assert.equal(doc.afterSchoolSettings.theme,'pororo');
    reject('updatePreferences',update({departureTime:'09:20'}));
    reject('updatePreferences',update({customImages:{step1:null}}));
    reject('updatePreferences',update({}, {},{shoes_away:null}),{dateKey:today,routineId:'morning'});
    reject('updatePreferences',update({theme:'unknown'}));
    reject('updatePreferences',update({}, {finalJingle:1}));
    """,
    """
    command('updatePreferences',update({}, {},{shoes_away:'data:image/png;base64,COMMON'}));
    for (const themeId of THEME_IDS) for (const stepId of AFTER_SCHOOL_STEP_IDS) {
      command('updatePreferences',{...update(),afterSchoolThemeImagePatch:{themeId,stepId,value:`data:image/png;base64,${themeId}${stepId}`}});
    }
    const saved=structuredClone(doc);
    command('updatePreferences',{...update(),afterSchoolThemeImagePatch:{themeId:'tayo',stepId:'bag_away',value:null}});
    saved.afterSchoolImagesByTheme.tayo.bag_away=null;
    saved.revision=doc.revision;
    assert.deepEqual(doc,saved);
    assert.equal(doc.afterSchoolImages.shoes_away,'data:image/png;base64,COMMON');
    reject('updatePreferences',{...update({}, {},{bag_away:null}),afterSchoolThemeImagePatch:{themeId:'tayo',stepId:'bag_away',value:null}});
    reject('updatePreferences',{...update(),afterSchoolThemeImagePatch:{themeId:'tayo',stepId:'step1',value:null}});
    reject('updatePreferences',{...update(),afterSchoolThemeImagePatch:{themeId:'unknown',stepId:'bag_away',value:null}});
    reject('updatePreferences',{...update(),afterSchoolThemeImagePatch:{themeId:'tayo',stepId:'bag_away',value:'blob:no'}});
    """,
    """
    command('selectRoutine');
    command('complete',{stepId:'shoes_away'});
    const previous=structuredClone(doc.days[today]);
    command('selectRoutine', {}, {dateKey:'2026-12-03',routineId:'morning'});
    assert.deepEqual(doc.days[today],previous);
    command('resetRoutine',{},context);
    assert.equal(doc.days['2026-12-03'].lastSelectedRoutineId,'morning');
    assert.equal(doc.days[today].lastSelectedRoutineId,'after_school');
    assert.equal(getRunView(doc,context).activeStepId,'shoes_away');
    assert.throws(()=>reduceRoutineCommand(doc,{context,expectedRevision:0,type:'complete',payload:{stepId:'shoes_away'}}),e=>e.code==='REVISION_CONFLICT' && e.document.revision===doc.revision);
    """,
    """
    reject('setMediaSelection',{themeId:'tayo',selection:{bag_away:''}});
    reject('setMediaSelection',{themeId:'tayo',selection:{bag_away:{}}});
    reject('setMediaSelection',{themeId:'tayo',selection:{step1:'id'}});
    reject('setMediaSelection',{themeId:'unknown',selection:{}});
    command('setMediaSelection',{themeId:'tayo',selection:{bag_away:'record-id'}});
    command('setMediaSelection',{themeId:'tayo',selection:{shoes_away:null}});
    assert.deepEqual(doc.days[today].after_school.mediaSelectionByTheme.tayo,{bag_away:'record-id',shoes_away:null});
    """,
], ids=["kst-and-definitions", "invalid-commands", "logical-vs-completion-order", "undo-hand-after-coat-restore",
        "reset-isolation-and-claims", "stored-invariants", "v1-historical-migration", "uncertain-legacy",
        "settings-split-and-scope", "sixteen-image-slots", "contexts-and-revisions", "media-selection-validation"])
def test_pure_state_contract(script: str) -> None:
    run_node(script)


def test_generated_documents_match_v2_schema() -> None:
    output = run_node("""
    const variants=[structuredClone(doc)];
    skippedFinish(); variants.push(structuredClone(doc));
    command('setCoatSkipped',{skipped:false}); variants.push(structuredClone(doc));
    command('complete',{stepId:'outerwear_away'}); variants.push(structuredClone(doc));
    command('updatePreferences',{...update({theme:'tayo'}),afterSchoolThemeImagePatch:{themeId:'pororo',stepId:'bag_away',value:'data:image/png;base64,TEST'}});
    variants.push(structuredClone(doc));
    console.log(JSON.stringify(variants));
    """)
    schema = json.loads((ROOT / "contracts/api/dashboard_state_v2.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    for variant in json.loads(output):
        validator.validate(variant)
