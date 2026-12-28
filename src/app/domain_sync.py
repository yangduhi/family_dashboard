"""Single declarative domain spec loader, schema generator, and build-time drift checker."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT_DIR / "contracts" / "domain_spec.json"
DOMAIN_SPEC: dict[str, Any] = json.loads(SPEC_PATH.read_text(encoding="utf-8"))

SUPPORTED_THEMES: tuple[str, ...] = tuple(DOMAIN_SPEC["themes"])
ROUTINE_IDS: tuple[str, ...] = tuple(DOMAIN_SPEC["routines"]["ids"])
MORNING_STEP_IDS: tuple[str, ...] = tuple(DOMAIN_SPEC["routines"]["morningStepIds"])
AFTER_SCHOOL_STEP_IDS: tuple[str, ...] = tuple(DOMAIN_SPEC["routines"]["afterSchoolStepIds"])
SKIPPABLE_AFTER_SCHOOL_STEP_ID: str = DOMAIN_SPEC["routines"]["skippableAfterSchoolStepId"]

SHARED_IMAGE_KEYS: tuple[str, ...] = (
    "mascot",
    *(f"mascot_{theme}" for theme in SUPPORTED_THEMES),
    "stamp",
    *(f"stamp_{theme}" for theme in SUPPORTED_THEMES),
)
CUSTOM_IMAGE_KEYS: tuple[str, ...] = (*SHARED_IMAGE_KEYS, *MORNING_STEP_IDS)

FIXED_LOCATION: dict[str, Any] = dict(DOMAIN_SPEC["fixedLocation"])
DEFAULTS: dict[str, Any] = dict(DOMAIN_SPEC["defaults"])
LIMITS: dict[str, int] = dict(DOMAIN_SPEC["limits"])
PATTERNS: dict[str, str] = dict(DOMAIN_SPEC["patterns"])

MAX_BODY_BYTES: int = LIMITS["maxBodyBytes"]
MAX_REVISION: int = LIMITS["maxRevision"]
MAX_IMAGE_LENGTH: int = LIMITS["maxImageLength"]


def _image_keys_for(keys: tuple[str, ...], ref: str) -> dict[str, dict[str, str]]:
    return {key: {"$ref": ref} for key in keys}


def build_v1_schema(spec: dict[str, Any] | None = None) -> dict[str, Any]:
    s = spec or DOMAIN_SPEC
    limits = s["limits"]
    patterns = s["patterns"]
    themes = list(s["themes"])
    all_img_keys = (
        "mascot",
        *(f"mascot_{t}" for t in themes),
        "stamp",
        *(f"stamp_{t}" for t in themes),
        *s["routines"]["morningStepIds"],
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "FamilyDashboardState",
        "type": "object",
        "required": [
            "theme", "childName", "schoolLabel", "departureTime", "prepStartTime",
            "stepsCompleted", "lastStampedDate", "location", "soundEnabled",
            "ttsEnabled", "customImages",
        ],
        "properties": {
            "theme": {"type": "string", "enum": themes, "description": "부모 설정 창에서만 전환 가능한 대시보드 테마"},
            "childName": {"type": "string", "minLength": 1, "maxLength": limits["childNameMaxLength"]},
            "schoolLabel": {"type": "string", "minLength": 1, "maxLength": limits["schoolLabelMaxLength"]},
            "departureTime": {"type": "string", "minLength": 5, "maxLength": 5, "pattern": patterns["time"]},
            "prepStartTime": {"type": "string", "minLength": 5, "maxLength": 5, "pattern": patterns["time"]},
            "stepsCompleted": {"type": "array", "items": {"type": "boolean"}, "minItems": 4, "maxItems": 4},
            "lastStampedDate": {"type": "string", "minLength": 10, "maxLength": 10, "pattern": patterns["date"], "format": "date"},
            "location": {
                "type": "object",
                "required": ["id", "name", "lat", "lon"],
                "properties": {
                    "id": {"type": "string", "minLength": 1, "maxLength": limits["locationIdMaxLength"]},
                    "name": {"type": "string", "minLength": 1, "maxLength": limits["locationNameMaxLength"]},
                    "lat": {"type": "number", "minimum": -90, "maximum": 90},
                    "lon": {"type": "number", "minimum": -180, "maximum": 180},
                },
                "additionalProperties": False,
            },
            "soundEnabled": {"type": "boolean"},
            "ttsEnabled": {"type": "boolean"},
            "customImages": {
                "type": "object",
                "properties": _image_keys_for(all_img_keys, "#/$defs/nullableImage"),
                "additionalProperties": False,
            },
        },
        "additionalProperties": False,
        "$defs": {
            "nullableImage": {"type": ["string", "null"], "maxLength": limits["maxImageLength"]},
        },
    }


def _done_order_rules(step_ids: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "if": {"properties": {"steps": {"properties": {step_id: {"const": "done"}}}}},
            "then": {"properties": {"doneOrder": {"contains": {"const": step_id}}}},
            "else": {"properties": {"doneOrder": {"not": {"contains": {"const": step_id}}}}},
        }
        for step_id in step_ids
    ]


def build_v2_schema(spec: dict[str, Any] | None = None) -> dict[str, Any]:
    s = spec or DOMAIN_SPEC
    limits = s["limits"]
    patterns = s["patterns"]
    themes = list(s["themes"])
    morning_steps = list(s["routines"]["morningStepIds"])
    after_steps = list(s["routines"]["afterSchoolStepIds"])
    skippable = s["routines"]["skippableAfterSchoolStepId"]
    shared_img_keys = tuple(
        key for prefix in ("mascot", "stamp") for key in (prefix, *(f"{prefix}_{t}" for t in themes))
    )
    morning_img_keys = (*shared_img_keys, *morning_steps)

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "FamilyDashboardStateV2",
        "description": "R5 기준의 완전한 v2 상태 설계 계약이다. afterSchoolSettings는 선택 필드이며 기존 v2 문서도 허용한다.",
        "type": "object",
        "required": [
            "schemaVersion", "revision", "legacyV1Imported",
            "preferences", "feedback", "afterSchoolImages", "days",
        ],
        "properties": {
            "schemaVersion": {"type": "integer", "const": 2},
            "revision": {"$ref": "#/$defs/revision"},
            "legacyV1Imported": {"type": "boolean"},
            "preferences": {
                "type": "object",
                "required": [
                    "theme", "childName", "schoolLabel", "departureTime", "prepStartTime",
                    "location", "soundEnabled", "ttsEnabled", "customImages",
                ],
                "properties": {
                    "theme": {"$ref": "#/$defs/theme"},
                    "childName": {"$ref": "#/$defs/childName"},
                    "schoolLabel": {"type": "string", "minLength": 1, "maxLength": limits["schoolLabelMaxLength"]},
                    "departureTime": {"$ref": "#/$defs/time"},
                    "prepStartTime": {"$ref": "#/$defs/time"},
                    "location": {"$ref": "#/$defs/location"},
                    "soundEnabled": {"type": "boolean"},
                    "ttsEnabled": {"type": "boolean"},
                    "customImages": {
                        "type": "object",
                        "properties": _image_keys_for(morning_img_keys, "#/$defs/nullableLegacyImage"),
                        "additionalProperties": False,
                    },
                },
                "additionalProperties": False,
            },
            "feedback": {"$ref": "#/$defs/feedback"},
            "afterSchoolSettings": {
                "type": "object",
                "required": ["theme", "childName", "soundEnabled", "ttsEnabled", "feedback", "customImages"],
                "properties": {
                    "theme": {"$ref": "#/$defs/theme"},
                    "childName": {"$ref": "#/$defs/childName"},
                    "soundEnabled": {"type": "boolean"},
                    "ttsEnabled": {"type": "boolean"},
                    "feedback": {"$ref": "#/$defs/feedback"},
                    "customImages": {
                        "type": "object",
                        "properties": _image_keys_for(shared_img_keys, "#/$defs/nullableLegacyImage"),
                        "additionalProperties": False,
                    },
                },
                "additionalProperties": False,
            },
            "afterSchoolImages": {
                "type": "object",
                "required": after_steps,
                "properties": _image_keys_for(tuple(after_steps), "#/$defs/nullableDataImage"),
                "additionalProperties": False,
            },
            "afterSchoolImagesByTheme": {
                "type": "object",
                "propertyNames": {"$ref": "#/$defs/theme"},
                "additionalProperties": {"$ref": "#/$defs/afterSchoolThemeImages"},
            },
            "days": {
                "type": "object",
                "propertyNames": {"$ref": "#/$defs/date"},
                "additionalProperties": {"$ref": "#/$defs/day"},
            },
        },
        "additionalProperties": False,
        "$defs": {
            "theme": {"type": "string", "enum": themes},
            "childName": {"type": "string", "minLength": 1, "maxLength": limits["childNameMaxLength"]},
            "time": {"type": "string", "minLength": 5, "maxLength": 5, "pattern": patterns["time"]},
            "location": {
                "type": "object",
                "required": ["id", "name", "lat", "lon"],
                "properties": {
                    "id": {"type": "string", "minLength": 1, "maxLength": limits["locationIdMaxLength"]},
                    "name": {"type": "string", "minLength": 1, "maxLength": limits["locationNameMaxLength"]},
                    "lat": {"type": "number", "minimum": -90, "maximum": 90},
                    "lon": {"type": "number", "minimum": -180, "maximum": 180},
                },
                "additionalProperties": False,
            },
            "feedback": {
                "type": "object",
                "required": ["finalJingle", "reduceMotion"],
                "properties": {"finalJingle": {"type": "boolean"}, "reduceMotion": {"type": "boolean"}},
                "additionalProperties": False,
            },
            "nullableLegacyImage": {"type": ["string", "null"], "maxLength": limits["maxImageLength"]},
            "nullableDataImage": {
                "type": ["string", "null"],
                "maxLength": limits["maxImageLength"],
                "pattern": patterns["dataImageUrl"],
            },
            "afterSchoolThemeImages": {
                "type": "object",
                "properties": _image_keys_for(tuple(after_steps), "#/$defs/nullableDataImage"),
                "additionalProperties": False,
            },
            "revision": {"type": "integer", "minimum": 0, "maximum": limits["maxRevision"]},
            "date": {"type": "string", "minLength": 10, "maxLength": 10, "pattern": patterns["date"], "format": "date"},
            "mediaRecordId": {"type": ["string", "null"], "minLength": 1, "pattern": patterns["mediaRecordIdForbiddenPrefix"]},
            "morningMediaMap": {
                "type": "object",
                "properties": _image_keys_for(tuple(morning_steps), "#/$defs/mediaRecordId"),
                "additionalProperties": False,
            },
            "afterSchoolMediaMap": {
                "type": "object",
                "properties": _image_keys_for(tuple(after_steps), "#/$defs/mediaRecordId"),
                "additionalProperties": False,
            },
            "day": {
                "type": "object",
                "required": ["lastSelectedRoutineId", *s["routines"]["ids"]],
                "properties": {
                    "lastSelectedRoutineId": {"enum": list(s["routines"]["ids"])},
                    "morning": {"$ref": "#/$defs/morningRun"},
                    "after_school": {"$ref": "#/$defs/afterSchoolRun"},
                },
                "additionalProperties": False,
            },
            "run": {
                "type": "object",
                "required": ["steps", "doneOrder", "finaleClaimed", "mediaSelectionByTheme"],
                "properties": {
                    "steps": {"type": "object"},
                    "doneOrder": {"type": "array", "items": {"type": "string"}, "uniqueItems": True, "maxItems": 4},
                    "finaleClaimed": {"type": "boolean"},
                    "mediaSelectionByTheme": {"type": "object"},
                },
                "additionalProperties": False,
            },
            "morningRun": {
                "type": "object",
                "allOf": [{"$ref": "#/$defs/run"}, *_done_order_rules(morning_steps)],
                "properties": {
                    "steps": {
                        "type": "object",
                        "required": morning_steps,
                        "properties": {step: {"enum": ["pending", "done"]} for step in morning_steps},
                        "additionalProperties": False,
                    },
                    "doneOrder": {"items": {"enum": morning_steps}},
                    "mediaSelectionByTheme": {
                        "type": "object",
                        "propertyNames": {"$ref": "#/$defs/theme"},
                        "additionalProperties": {"$ref": "#/$defs/morningMediaMap"},
                    },
                },
            },
            "afterSchoolRun": {
                "type": "object",
                "allOf": [{"$ref": "#/$defs/run"}, *_done_order_rules(after_steps)],
                "properties": {
                    "steps": {
                        "type": "object",
                        "required": after_steps,
                        "properties": {
                            step: {"enum": ["pending", "done", "skipped"] if step == skippable else ["pending", "done"]}
                            for step in after_steps
                        },
                        "additionalProperties": False,
                    },
                    "doneOrder": {"items": {"enum": after_steps}},
                    "mediaSelectionByTheme": {
                        "type": "object",
                        "propertyNames": {"$ref": "#/$defs/theme"},
                        "additionalProperties": {"$ref": "#/$defs/afterSchoolMediaMap"},
                    },
                },
            },
        },
    }


def _js_section_routines(spec: dict[str, Any]) -> str:
    r = spec["routines"]
    return "\n".join([
        f"export const MORNING_STEP_IDS = Object.freeze({json.dumps(r['morningStepIds'])});",
        f"export const AFTER_SCHOOL_STEP_IDS = Object.freeze({json.dumps(r['afterSchoolStepIds'])});",
        f"export const ROUTINE_IDS = Object.freeze({json.dumps(r['ids'])});",
        f"export const THEME_IDS = Object.freeze({json.dumps(spec['themes'])});",
    ])


def _js_section_supplies(spec: dict[str, Any]) -> str:
    sup = spec["supplies"]
    return "\n".join([
        f"const deadlines = new Set({json.dumps(sup['deadlineStates'])});",
        f"const blockers = new Set({json.dumps(sup['blockers'])});",
        f"const EVENING_PREVIEW_HOUR_KST = {sup['eveningPreviewHourKst']};",
        f"const MAX_SUPPLIES_ITEMS = {sup['maxItems']};",
        f"const MAX_BULLETINS = {sup['maxBulletins']};",
        f"const MAX_PREPARATIONS = {sup['maxPreparations']};",
    ])


def _js_section_weather(spec: dict[str, Any]) -> str:
    w = spec["weather"]
    groups = ",\n".join(f"  {json.dumps(g, ensure_ascii=False)}" for g in w["codeGroups"])
    return "\n".join([
        f"export const FORECAST_MAX_AGE_MS = {w['forecastMaxAgeMs']};",
        f"export const TOMORROW_HOURS = Object.freeze({json.dumps(w['tomorrowHours'])});",
        f"const KST_OFFSET_MS = {w['kstOffsetMs']};",
        f"const CODE_GROUPS = [\n{groups},\n];",
    ])


def _splice_marker(text: str, section: str, body: str) -> str:
    start = f"// @generated:start domain-spec:{section}"
    end = f"// @generated:end domain-spec:{section}"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    replacement = f"{start}\n{body}\n{end}"
    updated, count = pattern.subn(lambda _m: replacement, text, count=1)
    if count != 1:
        raise ValueError(f"Missing marker block {section!r}")
    return updated


def _normalize_lf(raw: str) -> str:
    return raw.replace("\r\n", "\n")


def _check_or_write_text(path: Path, expected: str, *, write: bool, drifts: list[str], label: str) -> None:
    current = _normalize_lf(path.read_text(encoding="utf-8")) if path.exists() else None
    if current != expected:
        if write:
            path.write_text(expected, encoding="utf-8", newline="\n")
        else:
            drifts.append(f"Out of sync: {label}")


def sync_all(root: Path = ROOT_DIR, *, write: bool = False) -> list[str]:
    spec = json.loads((root / "contracts" / "domain_spec.json").read_text(encoding="utf-8"))
    drifts: list[str] = []

    v1_text = json.dumps(build_v1_schema(spec), ensure_ascii=False, indent=2) + "\n"
    v2_text = json.dumps(build_v2_schema(spec), ensure_ascii=False, indent=2) + "\n"
    _check_or_write_text(root / "contracts" / "api" / "dashboard_state.schema.json", v1_text, write=write, drifts=drifts, label="dashboard_state.schema.json")
    _check_or_write_text(root / "contracts" / "api" / "dashboard_state_v2.schema.json", v2_text, write=write, drifts=drifts, label="dashboard_state_v2.schema.json")

    sup_path = root / "contracts" / "api" / "supplies.schema.json"
    sup_raw = sup_path.read_text(encoding="utf-8")
    sup_lf = _normalize_lf(sup_raw)
    if write and sup_raw != sup_lf:
        sup_path.write_text(sup_lf, encoding="utf-8", newline="\n")
    sup_schema = json.loads(sup_lf)
    sup_spec = spec["supplies"]
    if (sup_schema["properties"]["schemaVersion"]["const"] != sup_spec["schemaVersion"]
            or sup_schema["properties"]["state"]["enum"] != sup_spec["states"]
            or sup_schema["properties"]["deadlineState"]["enum"] != sup_spec["deadlineStates"]
            or sup_schema["properties"]["items"]["maxItems"] != sup_spec["maxItems"]
            or sup_schema["properties"]["bulletins"]["maxItems"] != sup_spec["maxBulletins"]):
        drifts.append("Out of sync: supplies.schema.json")

    js_targets = [
        (root / "web" / "routines.js", "routines-constants", _js_section_routines(spec)),
        (root / "web" / "supplies.js", "supplies-constants", _js_section_supplies(spec)),
        (root / "web" / "routine_weather.js", "weather-constants", _js_section_weather(spec)),
    ]
    for path, section, body in js_targets:
        original = _normalize_lf(path.read_text(encoding="utf-8"))
        updated = _splice_marker(original, section, body)
        _check_or_write_text(path, updated, write=write, drifts=drifts, label=f"{path.name}:{section}")

    assets_js = _normalize_lf((root / "web" / "assets.js").read_text(encoding="utf-8"))
    for theme in spec["themes"]:
        if f"{theme}:" not in assets_js and f'"{theme}"' not in assets_js:
            drifts.append(f"web/assets.js missing theme {theme}")
    if f'id: "{spec["fixedLocation"]["id"]}"' not in assets_js:
        drifts.append("web/assets.js FIXED_LOCATION id mismatch")
    app_js = _normalize_lf((root / "web" / "app.js").read_text(encoding="utf-8"))
    if f'const DEFAULT_CHILD_NAME = "{spec["defaults"]["childName"]}";' not in app_js:
        drifts.append("web/app.js DEFAULT_CHILD_NAME mismatch")

    return drifts


def check_domain_sync(root: Path = ROOT_DIR) -> list[str]:
    return sync_all(root, write=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync or check domain_spec.json projections")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    drifts = sync_all(ROOT_DIR, write=args.write)
    if args.check and drifts:
        for item in drifts:
            print(item, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
