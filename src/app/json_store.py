"""Atomic JSON file replacement, storage/clock/asset ports, and concrete adapters."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Protocol


def decode_json(raw: str | bytes) -> Any:
    """Reject ambiguous objects and the decoder's non-JSON numeric extensions."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON field")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError("Invalid JSON number")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_constant)


def atomic_write_json(path: Path, data: dict[str, Any], *, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=indent, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class StatePort(Protocol):
    def load(self) -> Any | None: ...
    def save(self, data: dict[str, Any]) -> None: ...


class ClockPort(Protocol):
    def today_iso(self) -> str: ...


class AssetPort(Protocol):
    def read_asset(self, rel_path: str) -> tuple[bytes, str] | None: ...


class SystemClock:
    def today_iso(self) -> str:
        return dt.date.today().isoformat()


class FixedClock:
    def __init__(self, today: str) -> None:
        self._today = today

    def today_iso(self) -> str:
        return self._today


class JsonFilePort:
    def __init__(self, path: Path, *, indent: int | None = None) -> None:
        self.path = path
        self.indent = indent

    def load(self) -> Any | None:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        return decode_json(raw)

    def save(self, data: dict[str, Any]) -> None:
        atomic_write_json(self.path, data, indent=self.indent)


class InMemoryStatePort:
    """Thread-safe in-memory state repository with optional fault injection."""

    def __init__(
        self,
        initial: Any = None,
        *,
        fail_load: Exception | None = None,
        fail_save: Exception | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._data = copy.deepcopy(initial)
        self.fail_load = fail_load
        self.fail_save = fail_save

    def load(self) -> Any | None:
        with self._lock:
            if self.fail_load is not None:
                raise self.fail_load
            return copy.deepcopy(self._data)

    def save(self, data: dict[str, Any]) -> None:
        with self._lock:
            if self.fail_save is not None:
                raise self.fail_save
            self._data = copy.deepcopy(data)


_BAD_PATH_CHARS = frozenset('\x00\\:*?"<>|')


def is_safe_rel_path(rel_path: str) -> bool:
    if not rel_path or any(ord(ch) < 32 or ch in _BAD_PATH_CHARS for ch in rel_path):
        return False
    parts = rel_path.split("/")
    return not any(part in ("", ".", "..") for part in parts)


class FilesystemAssetPort:
    """Bounded stat-keyed static asset reader with Windows UNC/control-char defense."""

    def __init__(
        self,
        web_dir: Path,
        mime_types: dict[str, str],
        *,
        max_entries: int = 64,
        max_bytes: int = 32 * 1024 * 1024,
    ) -> None:
        self.web_root = web_dir.resolve()
        self.mime_types = mime_types
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, tuple[tuple[int, int, int], bytes, str]] = OrderedDict()
        self._cached_bytes = 0

    def read_asset(self, rel_path: str) -> tuple[bytes, str] | None:
        if not is_safe_rel_path(rel_path):
            return None
        try:
            target = (self.web_root / rel_path).resolve()
            if not target.is_relative_to(self.web_root) or not target.is_file():
                return None
            stat = target.stat()
            stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except OSError:
            return None

        with self._lock:
            cached = self._cache.get(rel_path)
            if cached is not None and cached[0] == stamp:
                self._cache.move_to_end(rel_path)
                return cached[1], cached[2]

        try:
            body = target.read_bytes()
        except OSError:
            return None
        mime = self.mime_types.get(target.suffix.lower(), "application/octet-stream")

        if len(body) <= self.max_bytes:
            with self._lock:
                old = self._cache.pop(rel_path, None)
                if old is not None:
                    self._cached_bytes -= len(old[1])
                self._cache[rel_path] = (stamp, body, mime)
                self._cached_bytes += len(body)
                while len(self._cache) > self.max_entries or self._cached_bytes > self.max_bytes:
                    _, (_, evicted, _) = self._cache.popitem(last=False)
                    self._cached_bytes -= len(evicted)
        return body, mime


class InMemoryAssetPort:
    def __init__(self, assets: dict[str, tuple[bytes, str]]) -> None:
        self._assets = dict(assets)

    def read_asset(self, rel_path: str) -> tuple[bytes, str] | None:
        if not is_safe_rel_path(rel_path):
            return None
        return self._assets.get(rel_path)
