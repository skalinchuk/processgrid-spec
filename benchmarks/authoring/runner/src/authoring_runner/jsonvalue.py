"""JSON values and the narrowing of untyped data read from YAML, JSON and HTTP responses."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

type JsonValue = bool | int | float | str | list[JsonValue] | dict[str, JsonValue] | None
type JsonObject = dict[str, JsonValue]


class DataError(ValueError):
    """Data that does not have the shape the runner expects."""


def as_object(value: object, where: str) -> JsonObject:
    """Return ``value`` as a JSON object, or raise naming ``where``."""
    if not isinstance(value, dict):
        raise DataError(f"{where}: expected an object")
    for key in cast(dict[object, object], value):
        if not isinstance(key, str):
            raise DataError(f"{where}: keys must be strings")
    return cast(JsonObject, value)


def as_list(value: object, where: str) -> list[JsonValue]:
    """Return ``value`` as a JSON array, or raise naming ``where``."""
    if not isinstance(value, list):
        raise DataError(f"{where}: expected a list")
    return cast(list[JsonValue], value)


def as_str(value: object, where: str) -> str:
    """Return ``value`` as a string, or raise naming ``where``."""
    if not isinstance(value, str):
        raise DataError(f"{where}: expected a string")
    return value


def as_int(value: object, where: str) -> int:
    """Return ``value`` as an integer (not a boolean), or raise naming ``where``."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise DataError(f"{where}: expected an integer")
    return value


def as_number(value: object, where: str) -> float:
    """Return ``value`` as a number (not a boolean), or raise naming ``where``."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise DataError(f"{where}: expected a number")
    return float(value)


def as_bool(value: object, where: str) -> bool:
    """Return ``value`` as a boolean, or raise naming ``where``."""
    if not isinstance(value, bool):
        raise DataError(f"{where}: expected a boolean")
    return value


def to_json(value: object) -> JsonValue:
    """Copy a value made of mappings, sequences and scalars into plain JSON data."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Mapping):
        return {str(k): to_json(v) for k, v in cast(Mapping[object, object], value).items()}
    if isinstance(value, Sequence):
        return [to_json(v) for v in cast(Sequence[object], value)]
    raise DataError(f"not JSON data: {type(value).__name__}")


def dumps(value: JsonValue) -> str:
    """Serialise ``value`` in the stable form the runner writes: sorted keys, two-space indent."""
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def read_json(path: Path) -> JsonValue:
    """Read a JSON file written by the runner."""
    return cast(JsonValue, json.loads(path.read_text(encoding="utf-8")))
