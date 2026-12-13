"""Atomic JSON file replacement shared by the local state APIs."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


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
