"""Check the proposed wire format offline before a v2 handler exists."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from app.server import default_dashboard_state


API_DIR = Path(__file__).resolve().parents[1] / "contracts" / "api"
MORNING = ("step1", "step2", "step3", "step4")
AFTER = ("shoes_away", "outerwear_away", "bag_away", "wash_hands")
THEMES = ("babyshark", "pororo", "tayo", "numberblocks", "numberblocks610", "carbot")
IMAGE = "data:image/png;base64,AA=="
AFTER_SETTINGS_FIELDS = ("theme", "childName", "soundEnabled", "ttsEnabled", "feedback", "customImages")
AFTER_CUSTOM_IMAGE_KEYS = ("mascot", "stamp") + tuple(
    f"{kind}_{theme}" for kind in ("mascot", "stamp") for theme in THEMES
)


@pytest.fixture(scope="module")
def write_validator():
    registry = Registry()
    for path in sorted(API_DIR.glob("dashboard_state*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        resource = Resource.from_contents(schema)
        registry = registry.with_resource(path.as_uri(), resource)
        if resource.id():
            registry = registry.with_resource(resource.id(), resource)
    write_uri = (API_DIR / "dashboard_state_v2_write.schema.json").as_uri()
    return Draft202012Validator({"$ref": write_uri}, registry=registry, format_checker=FormatChecker())


@pytest.fixture(scope="module")
def state_validator():
    schema = json.loads((API_DIR / "dashboard_state_v2.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def pending_run(steps):
    return {
        "steps": dict.fromkeys(steps, "pending"),
        "doneOrder": [],
        "finaleClaimed": False,
        "mediaSelectionByTheme": {},
    }


@pytest.fixture
def v2_write_request():
    day = "2028-02-29"
    preferences = default_dashboard_state(day)
    del preferences["stepsCompleted"], preferences["lastStampedDate"]
    # The local commit number and the optional server mirror number are independent.
    state = {
        "schemaVersion": 2, "revision": 7, "legacyV1Imported": True,
        "preferences": preferences, "feedback": {"finalJingle": True, "reduceMotion": False},
        "afterSchoolImages": dict.fromkeys(AFTER),
        "days": {day: {"lastSelectedRoutineId": "after_school",
                       "morning": pending_run(MORNING), "after_school": pending_run(AFTER)}},
    }
    return {"expectedServerRevision": 2, "state": state}


def test_proposed_v2_write_contract(write_validator, v2_write_request):
    request = v2_write_request
    state = request["state"]
    day = "2028-02-29"
    write_validator.validate(request)
    after = state["days"][day]["after_school"]
    after["steps"] = dict.fromkeys(AFTER, "done")
    after["steps"]["outerwear_away"] = "skipped"
    after["doneOrder"] = ["shoes_away", "bag_away", "wash_hands"]
    write_validator.validate(request)
    after["steps"]["outerwear_away"] = "done"
    after["doneOrder"].append("outerwear_away")
    write_validator.validate(request)

    for keys, invalid in [
        (("expectedServerRevision",), -1),
        (("state", "revision"), 2**53),
        (("state", "days"), {"2026-02-29": state["days"][day]}),
        (("state", "days", day, "morning", "steps", "step1"), "skipped"),
        (("state", "days", day, "after_school", "steps", "bag_away"), "skipped"),
        (("state", "days", day, "after_school", "doneOrder"), ["shoes_away"] * 4),
        (("state", "days", day, "after_school", "doneOrder"), list(AFTER[:3])),
        (("state", "afterSchoolImages"), {}),
        (("state", "preferences", "departureTime"), "25:00"),
        (("state", "supplies"), {}),
    ]:
        bad = copy.deepcopy(request)
        target = bad
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = invalid
        assert not write_validator.is_valid(bad), keys
    assert not write_validator.is_valid({"expectedRevision": 2, "state": state})


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("step", AFTER)
@pytest.mark.parametrize("value", [IMAGE, None])
def test_theme_image_single_slot(write_validator, v2_write_request, theme, step, value):
    v2_write_request["state"]["afterSchoolImagesByTheme"] = {theme: {step: value}}
    write_validator.validate(v2_write_request)


@pytest.mark.parametrize("images", [
    {},
    {theme: {} for theme in THEMES},
    {"tayo": {"bag_away": IMAGE}, "pororo": {"wash_hands": None}},
    {theme: {step: f"data:image/png;base64,{theme}_{step}" for step in AFTER}
     for theme in THEMES},
    {theme: dict.fromkeys(AFTER) for theme in THEMES},
])
def test_theme_image_sparse_and_full_maps(write_validator, v2_write_request, images):
    v2_write_request["state"]["afterSchoolImagesByTheme"] = images
    write_validator.validate(v2_write_request)


def test_theme_image_legacy_state_keeps_common_images(write_validator, v2_write_request):
    state = v2_write_request["state"]
    assert "afterSchoolImagesByTheme" not in state
    state["afterSchoolImages"] = dict.fromkeys(AFTER, IMAGE)
    write_validator.validate(v2_write_request)
    # Optional themed images never replace the required common image object.
    state["afterSchoolImagesByTheme"] = {"babyshark": {"shoes_away": None}}
    write_validator.validate(v2_write_request)
    del state["afterSchoolImages"]
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("step", AFTER)
def test_theme_images_do_not_relax_required_common_slots(write_validator, v2_write_request, step):
    state = v2_write_request["state"]
    state["afterSchoolImagesByTheme"] = {theme: dict.fromkeys(AFTER, IMAGE) for theme in THEMES}
    del state["afterSchoolImages"][step]
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("images", [
    None, [], IMAGE, 0, False,
    {"unknown": {}}, {"Babyshark": {}}, {"__proto__": {}},
    {"tayo": None}, {"tayo": []}, {"tayo": IMAGE},
    {"tayo": {"step1": IMAGE}}, {"pororo": {"bagAway": None}},
    {"babyshark": {"unknown": None}}, {"numberblocks": {"__proto__": None}},
    {"tayo": {"bag_away": IMAGE}, "unknown": {}},
    {"tayo": {"bag_away": IMAGE, "unknown": None}},
])
def test_theme_image_rejects_wrong_maps_and_keys(write_validator, v2_write_request, images):
    v2_write_request["state"]["afterSchoolImagesByTheme"] = images
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("value, valid", [
    (None, True),
    (IMAGE, True),
    ("data:image/webp;base64,AA==", True),
    ("data:image/svg+xml,%3Csvg/%3E", True),
    ("", False),
    ("https://example.invalid/image.png", False),
    ("blob:local-id", False),
    ("data:text/plain;base64,AA==", False),
    (IMAGE + "\nAA==", False),
    (IMAGE + "\n", False),
    (IMAGE + "\r", False),
    (IMAGE + "\r\n", False),
    (42, False), (False, False), ({}, False), ([], False),
    ("data:image/png,".ljust(2_000_000, "A"), True),
    ("data:image/png,".ljust(2_000_001, "A"), False),
], ids=["null", "png", "webp", "svg", "empty", "https", "blob", "text",
        "newline", "final-lf", "final-cr", "final-crlf", "number", "boolean", "object", "array", "at-limit", "over-limit"])
def test_theme_image_uses_common_nullable_image_contract(
    write_validator, v2_write_request, value, valid,
):
    for theme in THEMES:
        for step in AFTER:
            themed = copy.deepcopy(v2_write_request)
            themed["state"]["afterSchoolImagesByTheme"] = {theme: {step: value}}
            assert write_validator.is_valid(themed) is valid, (theme, step)
    for step in AFTER:
        common = copy.deepcopy(v2_write_request)
        common["state"]["afterSchoolImages"][step] = value
        assert write_validator.is_valid(common) is valid, step


@pytest.fixture
def after_school_settings():
    return {
        "theme": "pororo",
        "childName": "하원 친구",
        "soundEnabled": False,
        "ttsEnabled": False,
        "feedback": {"finalJingle": False, "reduceMotion": True},
        "customImages": dict.fromkeys(AFTER_CUSTOM_IMAGE_KEYS, IMAGE),
    }


@pytest.mark.parametrize("with_settings", [False, True], ids=["legacy-settings", "split-settings"])
@pytest.mark.parametrize("with_theme_images", [False, True], ids=["legacy-images", "theme-images"])
def test_r5_and_legacy_v2_contracts(
    state_validator, write_validator, v2_write_request, after_school_settings,
    with_settings, with_theme_images,
):
    state = v2_write_request["state"]
    if with_settings:
        state["afterSchoolSettings"] = after_school_settings
    if with_theme_images:
        state["afterSchoolImagesByTheme"] = {theme: dict.fromkeys(AFTER, IMAGE) for theme in THEMES}
    original = copy.deepcopy(v2_write_request)
    state_validator.validate(state)
    write_validator.validate(v2_write_request)
    # Validation accepts the stored form without inserting defaults or migrating it.
    assert v2_write_request == original


@pytest.mark.parametrize("field", ["preferences", "feedback", "afterSchoolImages"])
def test_split_settings_do_not_replace_legacy_required_fields(
    state_validator, write_validator, v2_write_request, after_school_settings, field,
):
    state = v2_write_request["state"]
    state["afterSchoolSettings"] = after_school_settings
    del state[field]
    assert not state_validator.is_valid(state)
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("images", [{}, dict.fromkeys(AFTER_CUSTOM_IMAGE_KEYS)])
def test_after_school_settings_accepts_all_themes_and_sparse_custom_images(
    state_validator, write_validator, v2_write_request, after_school_settings, theme, images,
):
    after_school_settings.update(theme=theme, customImages=images)
    v2_write_request["state"]["afterSchoolSettings"] = after_school_settings
    state_validator.validate(v2_write_request["state"])
    write_validator.validate(v2_write_request)


def test_mode_settings_can_differ_in_the_same_document(
    state_validator, write_validator, v2_write_request, after_school_settings,
):
    state = v2_write_request["state"]
    state["preferences"].update(
        theme="babyshark", childName="등원 친구", soundEnabled=True, ttsEnabled=True,
        customImages={**dict.fromkeys(AFTER_CUSTOM_IMAGE_KEYS, "legacy-morning-image"),
                      **dict.fromkeys(MORNING, IMAGE)},
    )
    state["feedback"] = {"finalJingle": True, "reduceMotion": False}
    state["afterSchoolSettings"] = after_school_settings
    original = copy.deepcopy(state)
    state_validator.validate(state)
    write_validator.validate(v2_write_request)
    assert state == original
    for key in ("theme", "childName", "soundEnabled", "ttsEnabled", "customImages"):
        assert state["preferences"][key] != state["afterSchoolSettings"][key]
    assert state["feedback"] != state["afterSchoolSettings"]["feedback"]


@pytest.mark.parametrize("field", AFTER_SETTINGS_FIELDS)
def test_present_after_school_settings_requires_complete_configuration(
    state_validator, write_validator, v2_write_request, after_school_settings, field,
):
    del after_school_settings[field]
    v2_write_request["state"]["afterSchoolSettings"] = after_school_settings
    assert not state_validator.is_valid(v2_write_request["state"])
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("settings", [None, {}, [], "settings", False])
def test_after_school_settings_rejects_invalid_objects(
    state_validator, write_validator, v2_write_request, settings,
):
    v2_write_request["state"]["afterSchoolSettings"] = settings
    assert not state_validator.is_valid(v2_write_request["state"])
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("path, value", [
    (("theme",), "unknown"), (("theme",), None),
    (("childName",), ""), (("childName",), "가" * 21), (("childName",), 42),
    (("soundEnabled",), 1), (("ttsEnabled",), "false"),
    (("feedback",), None), (("feedback",), {}),
    (("feedback", "finalJingle"), 1), (("feedback", "reduceMotion"), "true"),
    (("customImages",), None), (("customImages",), []),
])
def test_after_school_settings_reuses_existing_value_constraints(
    state_validator, write_validator, v2_write_request, after_school_settings, path, value,
):
    target = after_school_settings
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    v2_write_request["state"]["afterSchoolSettings"] = after_school_settings
    assert not state_validator.is_valid(v2_write_request["state"])
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("path, key", [
    *((("afterSchoolSettings",), key) for key in (
        "schoolLabel", "departureTime", "prepStartTime", "location", "stepsCompleted",
        "lastStampedDate", "afterSchoolImages", "afterSchoolImagesByTheme", "unknown", "routineId",
    )),
    *((("afterSchoolSettings", "customImages"), key) for key in (
        *MORNING, *AFTER, "mascot_unknown", "stamp_morning", "__proto__",
    )),
    (("afterSchoolSettings", "feedback"), "unknown"),
    (("preferences",), "afterSchoolSettings"),
    (("preferences",), "feedback"),
    *((("preferences", "customImages"), key) for key in AFTER),
    (("feedback",), "afterSchoolSettings"),
    (("afterSchoolImagesByTheme", "tayo"), "mascot"),
])
def test_unknown_keys_and_cross_mode_fields_are_rejected(
    state_validator, write_validator, v2_write_request, after_school_settings, path, key,
):
    state = v2_write_request["state"]
    state["afterSchoolSettings"] = after_school_settings
    state["afterSchoolImagesByTheme"] = {"tayo": {"bag_away": IMAGE}}
    target = state
    for part in path:
        target = target[part]
    target[key] = None
    assert not state_validator.is_valid(state), (path, key)
    assert not write_validator.is_valid(v2_write_request), (path, key)


@pytest.mark.parametrize("value, valid", [
    (None, True), (IMAGE, True), ("legacy-image-value", True), ("", True),
    (False, False), (42, False), ({}, False), ([], False),
    ("A" * 2_000_000, True), ("A" * 2_000_001, False),
], ids=["null", "image", "legacy-string", "empty-string", "boolean", "number",
        "object", "array", "at-limit", "over-limit"])
def test_after_school_mascot_stamp_reuses_existing_nullable_types(
    state_validator, write_validator, v2_write_request, after_school_settings, value, valid,
):
    state = v2_write_request["state"]
    state["afterSchoolSettings"] = after_school_settings
    for key in AFTER_CUSTOM_IMAGE_KEYS:
        for mode_field in ("preferences", "afterSchoolSettings"):
            candidate = copy.deepcopy(v2_write_request)
            candidate["state"][mode_field]["customImages"][key] = value
            assert state_validator.is_valid(candidate["state"]) is valid, (mode_field, key)
            assert write_validator.is_valid(candidate) is valid, (mode_field, key)


@pytest.mark.parametrize("field", [
    "routineId", "afterSchoolSettings", "preferencesPatch", "afterSchoolThemeImagePatch",
    "pre-r5-state-backup", "legacy-v1-backup",
])
def test_http_v2_write_rejects_local_command_fields(write_validator, v2_write_request, field):
    v2_write_request[field] = {}
    assert not write_validator.is_valid(v2_write_request)


@pytest.mark.parametrize("key", ["pre-r5-state-backup", "legacy-v1-backup"])
def test_local_backup_keys_are_not_api_state_fields(state_validator, write_validator, v2_write_request, key):
    v2_write_request["state"][key] = "local snapshot"
    assert not state_validator.is_valid(v2_write_request["state"])
    assert not write_validator.is_valid(v2_write_request)
