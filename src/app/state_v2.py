"""Validated optional local mirrors. Zero external runtime dependencies."""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from .domain_sync import (
    AFTER_SCHOOL_STEP_IDS,
    CUSTOM_IMAGE_KEYS,
    LIMITS,
    MAX_BODY_BYTES,
    MAX_IMAGE_LENGTH,
    MAX_REVISION,
    MORNING_STEP_IDS,
    ROUTINE_IDS,
    SHARED_IMAGE_KEYS,
    SUPPORTED_THEMES,
)
from .json_store import JsonFilePort, StatePort

API_DIR = Path(__file__).resolve().parents[2] / "contracts" / "api"
STATE_SCHEMA = json.loads((API_DIR / "dashboard_state_v2.schema.json").read_text(encoding="utf-8"))

_THEME_SET = frozenset(SUPPORTED_THEMES)
_ROUTINE_SET = frozenset(ROUTINE_IDS)
_MORNING_SET = frozenset(MORNING_STEP_IDS)
_AFTER_SET = frozenset(AFTER_SCHOOL_STEP_IDS)
_SHARED_IMG_SET = frozenset(SHARED_IMAGE_KEYS)
_MORNING_IMG_SET = frozenset(CUSTOM_IMAGE_KEYS)
_TOP_REQ = frozenset(("schemaVersion", "revision", "legacyV1Imported", "preferences", "feedback", "afterSchoolImages", "days"))
_TOP_OPT = frozenset(("afterSchoolSettings", "afterSchoolImagesByTheme"))
_TOP_ALL = _TOP_REQ | _TOP_OPT
_PREF_KEYS = frozenset(("theme", "childName", "schoolLabel", "departureTime", "prepStartTime", "location", "soundEnabled", "ttsEnabled", "customImages"))
_AFTER_SETTING_KEYS = frozenset(("theme", "childName", "soundEnabled", "ttsEnabled", "feedback", "customImages"))
_FEEDBACK_KEYS = frozenset(("finalJingle", "reduceMotion"))
_LOC_KEYS = frozenset(("id", "name", "lat", "lon"))
_DAY_KEYS = frozenset(("lastSelectedRoutineId", "morning", "after_school"))
_RUN_KEYS = frozenset(("steps", "doneOrder", "finaleClaimed", "mediaSelectionByTheme"))
_MORNING_STATUSES = frozenset(("pending", "done"))
_AFTER_COAT_STATUSES = frozenset(("pending", "done", "skipped"))
_VALID_TIMES = frozenset(f"{h:02d}:{m:02d}" for h in range(24) for m in range(60))

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_DATA_IMG_HEADER_RE = re.compile(r"data:image/[A-Za-z0-9.+-]+(?:;[^,\r\n]*)?\Z")
_MEDIA_ID_BAD_RE = re.compile(r"(?:blob|data):", re.IGNORECASE | re.ASCII)

_CHILD_NAME_MAX = LIMITS["childNameMaxLength"]
_SCHOOL_LABEL_MAX = LIMITS["schoolLabelMaxLength"]
_LOC_ID_MAX = LIMITS["locationIdMaxLength"]
_LOC_NAME_MAX = LIMITS["locationNameMaxLength"]


class StateV2Error(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def _fail() -> StateV2Error:
    return StateV2Error(400, "INVALID_STATE")


def _safe_int(value: Any, *, max_val: int = MAX_REVISION) -> int | None:
    t = type(value)
    if t is int:
        return value if 0 <= value <= max_val else None
    if t is float and math.isfinite(value) and value.is_integer() and 0.0 <= value <= max_val:
        return int(value)
    return None


def _revision(value: Any) -> bool:
    return _safe_int(value) is not None


def _check_str(value: Any, min_len: int, max_len: int) -> str:
    if type(value) is not str or not (min_len <= len(value) <= max_len):
        raise _fail()
    if not value.isascii() and _SURROGATE_RE.search(value) is not None:
        raise _fail()
    return value


@lru_cache(maxsize=2048)
def _is_valid_date(value: str) -> bool:
    if _DATE_RE.match(value) is None:
        return False
    try:
        dt.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _check_legacy_image(value: Any) -> str | None:
    if value is None:
        return None
    return _check_str(value, 0, MAX_IMAGE_LENGTH)


def _check_data_image(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str or len(value) > MAX_IMAGE_LENGTH or "\r" in value or "\n" in value:
        raise _fail()
    comma = value.find(",")
    if comma == -1 or _DATA_IMG_HEADER_RE.match(value[:comma]) is None:
        raise _fail()
    if not value.isascii() and _SURROGATE_RE.search(value) is not None:
        raise _fail()
    return value


def _check_media_id(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str or len(value) < 1 or _MEDIA_ID_BAD_RE.match(value) is not None:
        raise _fail()
    if not value.isascii() and _SURROGATE_RE.search(value) is not None:
        raise _fail()
    return value


def _check_image_map(raw: Any, allowed: frozenset[str], *, required: bool, data_only: bool) -> dict[str, str | None]:
    if type(raw) is not dict or not (raw.keys() <= allowed):
        raise _fail()
    if required and len(raw) != len(allowed):
        raise _fail()
    checker = _check_data_image if data_only else _check_legacy_image
    return {k: checker(v) for k, v in raw.items()}


def _check_feedback(raw: Any) -> dict[str, bool]:
    if type(raw) is not dict or raw.keys() != _FEEDBACK_KEYS:
        raise _fail()
    fj = raw["finalJingle"]
    rm = raw["reduceMotion"]
    if type(fj) is not bool or type(rm) is not bool:
        raise _fail()
    return {"finalJingle": fj, "reduceMotion": rm}


def _check_location(raw: Any) -> dict[str, Any]:
    if type(raw) is not dict or raw.keys() != _LOC_KEYS:
        raise _fail()
    loc_id = _check_str(raw["id"], 1, _LOC_ID_MAX)
    name = _check_str(raw["name"], 1, _LOC_NAME_MAX)
    lat = raw["lat"]
    lon = raw["lon"]
    if type(lat) not in (int, float) or not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        raise _fail()
    if type(lon) not in (int, float) or not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        raise _fail()
    return {"id": loc_id, "name": name, "lat": lat, "lon": lon}


def _check_preferences(raw: Any) -> dict[str, Any]:
    if type(raw) is not dict or raw.keys() != _PREF_KEYS:
        raise _fail()
    theme = raw["theme"]
    if type(theme) is not str or theme not in _THEME_SET:
        raise _fail()
    child_name = _check_str(raw["childName"], 1, _CHILD_NAME_MAX)
    school_label = _check_str(raw["schoolLabel"], 1, _SCHOOL_LABEL_MAX)
    dep = raw["departureTime"]
    prep = raw["prepStartTime"]
    if type(dep) is not str or dep not in _VALID_TIMES or type(prep) is not str or prep not in _VALID_TIMES:
        raise _fail()
    sound = raw["soundEnabled"]
    tts = raw["ttsEnabled"]
    if type(sound) is not bool or type(tts) is not bool:
        raise _fail()
    return {
        "theme": theme,
        "childName": child_name,
        "schoolLabel": school_label,
        "departureTime": dep,
        "prepStartTime": prep,
        "location": _check_location(raw["location"]),
        "soundEnabled": sound,
        "ttsEnabled": tts,
        "customImages": _check_image_map(raw["customImages"], _MORNING_IMG_SET, required=False, data_only=False),
    }


def _check_after_school_settings(raw: Any) -> dict[str, Any]:
    if type(raw) is not dict or raw.keys() != _AFTER_SETTING_KEYS:
        raise _fail()
    theme = raw["theme"]
    if type(theme) is not str or theme not in _THEME_SET:
        raise _fail()
    child_name = _check_str(raw["childName"], 1, _CHILD_NAME_MAX)
    sound = raw["soundEnabled"]
    tts = raw["ttsEnabled"]
    if type(sound) is not bool or type(tts) is not bool:
        raise _fail()
    return {
        "theme": theme,
        "childName": child_name,
        "soundEnabled": sound,
        "ttsEnabled": tts,
        "feedback": _check_feedback(raw["feedback"]),
        "customImages": _check_image_map(raw["customImages"], _SHARED_IMG_SET, required=False, data_only=False),
    }


def _check_run(raw: Any, *, after_school: bool) -> dict[str, Any]:
    if type(raw) is not dict or raw.keys() != _RUN_KEYS:
        raise _fail()
    steps = raw["steps"]
    expected_steps = _AFTER_SET if after_school else _MORNING_SET
    if type(steps) is not dict or steps.keys() != expected_steps:
        raise _fail()
    clean_steps: dict[str, str] = {}
    done_steps: set[str] = set()
    for step_id, status in steps.items():
        allowed = _AFTER_COAT_STATUSES if (after_school and step_id == "outerwear_away") else _MORNING_STATUSES
        if type(status) is not str or status not in allowed:
            raise _fail()
        clean_steps[step_id] = status
        if status == "done":
            done_steps.add(step_id)

    done_order = raw["doneOrder"]
    if type(done_order) is not list or len(done_order) != len(done_steps):
        raise _fail()
    seen_order: set[str] = set()
    for item in done_order:
        if type(item) is not str or item not in done_steps or item in seen_order:
            raise _fail()
        seen_order.add(item)

    finale = raw["finaleClaimed"]
    if type(finale) is not bool:
        raise _fail()

    media_map = raw["mediaSelectionByTheme"]
    if type(media_map) is not dict or not (media_map.keys() <= _THEME_SET):
        raise _fail()
    clean_media: dict[str, dict[str, str | None]] = {}
    for theme_id, sel in media_map.items():
        if type(sel) is not dict or not (sel.keys() <= expected_steps):
            raise _fail()
        clean_media[theme_id] = {k: _check_media_id(v) for k, v in sel.items()}

    return {
        "steps": clean_steps,
        "doneOrder": list(done_order),
        "finaleClaimed": finale,
        "mediaSelectionByTheme": clean_media,
    }


def validate_state_v2(state: Any) -> dict[str, Any]:
    """Single-pass validate-and-clone without inserting defaults or migrating data."""
    if type(state) is not dict:
        raise _fail()
    ks = state.keys()
    if not (_TOP_REQ <= ks <= _TOP_ALL):
        raise _fail()

    sv = state["schemaVersion"]
    if not ((type(sv) is int and sv == 2) or (type(sv) is float and sv == 2.0)):
        raise _fail()
    rev = _safe_int(state["revision"])
    if rev is None:
        raise _fail()
    legacy_imp = state["legacyV1Imported"]
    if type(legacy_imp) is not bool:
        raise _fail()

    out: dict[str, Any] = {
        "schemaVersion": 2,
        "revision": rev,
        "legacyV1Imported": legacy_imp,
        "preferences": _check_preferences(state["preferences"]),
        "feedback": _check_feedback(state["feedback"]),
    }

    if "afterSchoolSettings" in state:
        out["afterSchoolSettings"] = _check_after_school_settings(state["afterSchoolSettings"])

    out["afterSchoolImages"] = _check_image_map(state["afterSchoolImages"], _AFTER_SET, required=True, data_only=True)

    if "afterSchoolImagesByTheme" in state:
        by_theme = state["afterSchoolImagesByTheme"]
        if type(by_theme) is not dict or not (by_theme.keys() <= _THEME_SET):
            raise _fail()
        out["afterSchoolImagesByTheme"] = {
            theme_id: _check_image_map(slot_map, _AFTER_SET, required=False, data_only=True)
            for theme_id, slot_map in by_theme.items()
        }

    days = state["days"]
    if type(days) is not dict:
        raise _fail()
    clean_days: dict[str, dict[str, Any]] = {}
    for date_key, day in days.items():
        if type(date_key) is not str or not _is_valid_date(date_key):
            raise _fail()
        if type(day) is not dict or day.keys() != _DAY_KEYS:
            raise _fail()
        last_routine = day["lastSelectedRoutineId"]
        if type(last_routine) is not str or last_routine not in _ROUTINE_SET:
            raise _fail()
        clean_days[date_key] = {
            "lastSelectedRoutineId": last_routine,
            "morning": _check_run(day["morning"], after_school=False),
            "after_school": _check_run(day["after_school"], after_school=True),
        }
    out["days"] = clean_days
    return out


class _CompiledStateV2Validator:
    """Zero-dependency validator facade compatible with jsonschema's is_valid/validate."""

    def is_valid(self, state: Any) -> bool:
        try:
            validate_state_v2(state)
            return True
        except StateV2Error:
            return False

    def validate(self, state: Any) -> None:
        validate_state_v2(state)


STATE_VALIDATOR = _CompiledStateV2Validator()


def validate_envelope(payload: Any) -> dict[str, Any]:
    if type(payload) is not dict or payload.keys() != {"serverRevision", "state"}:
        raise StateV2Error(500, "STATE_READ_FAILED")
    rev = _safe_int(payload["serverRevision"])
    if rev is None or (payload["state"] is None) != (rev == 0):
        raise StateV2Error(500, "STATE_READ_FAILED")
    try:
        state = None if payload["state"] is None else validate_state_v2(payload["state"])
    except StateV2Error as exc:
        raise StateV2Error(500, "STATE_READ_FAILED") from exc
    return {"serverRevision": rev, "state": state}


def _clone_v2_value(v: Any) -> Any:
    if type(v) is dict:
        return {k: _clone_v2_value(val) for k, val in v.items()}
    if type(v) is list:
        return list(v)
    return v


class StateV2Store:
    def __init__(self, path: Path | None = None, *, port: StatePort | None = None):
        self.path = path
        self._port = port if port is not None else (JsonFilePort(path, indent=None) if path is not None else None)
        self._lock = threading.Lock()
        self._envelope: dict[str, Any] = {"serverRevision": 0, "state": None}
        self._read_failed = False
        if self._port is not None:
            try:
                loaded = self._port.load()
                if loaded is not None:
                    self._envelope = validate_envelope(loaded)
            except (OSError, UnicodeError, ValueError, StateV2Error, RecursionError, OverflowError):
                # Retain corrupt originals; neither GET nor POST may invent an empty mirror.
                self._read_failed = True
        self._cached_bytes = (
            b"" if self._read_failed
            else json.dumps(self._envelope, ensure_ascii=False, allow_nan=False).encode("utf-8")
        )

    def read(self) -> dict[str, Any]:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            return _clone_v2_value(self._envelope)

    def read_json_bytes(self) -> bytes:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            return self._cached_bytes

    def write(self, payload: Any) -> dict[str, Any]:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            if type(payload) is not dict or payload.keys() != {"expectedServerRevision", "state"}:
                raise _fail()
            expected_rev = _safe_int(payload["expectedServerRevision"])
            if expected_rev is None:
                raise _fail()
            state = validate_state_v2(payload["state"])
            previous = self._envelope["serverRevision"]
            if expected_rev != previous or previous == MAX_REVISION:
                raise StateV2Error(409, "REVISION_CONFLICT")
            candidate = {"serverRevision": previous + 1, "state": state}
            encoded = json.dumps(candidate, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if self._port is not None:
                try:
                    self._port.save(candidate)
                except OSError as exc:
                    raise StateV2Error(500, "STATE_WRITE_FAILED") from exc
            self._envelope = candidate
            self._cached_bytes = encoded
            return _clone_v2_value(candidate)
