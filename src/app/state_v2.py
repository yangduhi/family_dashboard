"""Validated optional local mirrors. The browser owns its independent revision."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

MAX_BODY_BYTES = 5_000_000
MAX_REVISION = 2**53 - 1
API_DIR = Path(__file__).resolve().parents[2] / "contracts" / "api"
STATE_SCHEMA = json.loads((API_DIR / "dashboard_state_v2.schema.json").read_text(encoding="utf-8"))
STATE_VALIDATOR = Draft202012Validator(STATE_SCHEMA, format_checker=FormatChecker())


class StateV2Error(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def _revision(value: Any) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and 0 <= value <= MAX_REVISION and value == int(value))


def validate_state_v2(state: Any) -> dict[str, Any]:
    """Validate without inserting defaults, dropping fields or migrating data."""
    if not STATE_VALIDATOR.is_valid(state):
        raise StateV2Error(400, "INVALID_STATE")
    # JSON's numeric type excludes the Python decoder's NaN/Infinity extension.
    try:
        json.dumps(state, allow_nan=False)
    except (ValueError, TypeError, OverflowError) as exc:
        raise StateV2Error(400, "INVALID_STATE") from exc
    return copy.deepcopy(state)


def validate_envelope(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) != {"serverRevision", "state"}:
        raise StateV2Error(500, "STATE_READ_FAILED")
    revision = payload["serverRevision"]
    if not _revision(revision) or (payload["state"] is None) != (revision == 0):
        raise StateV2Error(500, "STATE_READ_FAILED")
    try:
        state = None if payload["state"] is None else validate_state_v2(payload["state"])
    except StateV2Error as exc:
        raise StateV2Error(500, "STATE_READ_FAILED") from exc
    return {"serverRevision": int(revision), "state": state}


def _atomic_write_json(path: Path, envelope: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(envelope, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class StateV2Store:
    def __init__(self, path: Path | None = None):
        self.path = path
        self._lock = threading.Lock()
        self._envelope: dict[str, Any] = {"serverRevision": 0, "state": None}
        self._read_failed = False
        if path is not None:
            try:
                self._envelope = validate_envelope(json.loads(path.read_text(encoding="utf-8")))
            except FileNotFoundError:
                pass
            except (OSError, UnicodeError, ValueError, StateV2Error, RecursionError):
                # Retain corrupt originals; neither GET nor POST may invent an empty mirror.
                self._read_failed = True

    def read(self) -> dict[str, Any]:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            return copy.deepcopy(self._envelope)

    def write(self, payload: Any) -> dict[str, Any]:
        with self._lock:
            if self._read_failed:
                raise StateV2Error(500, "STATE_READ_FAILED")
            if (not isinstance(payload, dict) or set(payload) != {"expectedServerRevision", "state"}
                    or not _revision(payload["expectedServerRevision"])):
                raise StateV2Error(400, "INVALID_STATE")
            state = validate_state_v2(payload["state"])
            previous = self._envelope["serverRevision"]
            if payload["expectedServerRevision"] != previous or previous == MAX_REVISION:
                raise StateV2Error(409, "REVISION_CONFLICT")
            candidate = {"serverRevision": previous + 1, "state": state}
            if self.path is not None:
                try:
                    _atomic_write_json(self.path, candidate)
                except OSError as exc:
                    raise StateV2Error(500, "STATE_WRITE_FAILED") from exc
            self._envelope = candidate
            return copy.deepcopy(candidate)
