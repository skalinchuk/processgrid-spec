"""Cross-check of the prototype against two existing CEL libraries for Python.

Every CEL expression of the intents that the prototype accepts is evaluated by cel-python
(package `cel-python`, module `celpy`) and by the Rust-based `common-expression-language`
(module `cel`), with the same values. Agreement is evidence that the profile behaves as a subset
of CEL; a disagreement is either a deviation of the profile or a defect of a library.
"""

from __future__ import annotations

import datetime as dt
import importlib
from collections.abc import Mapping
from typing import Any

from expressions.cel import api as cel_api
from expressions.cel.evaluator import Value, bind, to_json
from expressions.cel.values import NANOS, Duration, Timestamp
from expressions.common.diagnostics import Json

_celpy: Any = importlib.import_module("celpy")
_cel_rust: Any = importlib.import_module("cel")

LIBRARIES = ("cel-python", "common-expression-language")


def bound_values(schemas: Mapping[str, Json], values: Mapping[str, Json]) -> dict[str, Json]:
    """The values of the scopes as the profile sees them: integers as int, numbers as double."""
    types = cel_api.scope_types(schemas)
    out: dict[str, Json] = {}
    for name, type_ in types.items():
        value: Value = bind(values[name], type_, f"/{name}")
        out[name] = to_json(value)
    return out


def evaluate(library: str, expression: str, values: Mapping[str, Json]) -> Json:
    """Evaluate with one of the libraries; raise its error unchanged."""
    if library == "cel-python":
        environment: Any = _celpy.Environment()
        program: Any = environment.program(environment.compile(expression))
        activation = {name: _celpy.json_to_cel(value) for name, value in values.items()}
        return _plain(program.evaluate(activation))
    return _plain(_cel_rust.evaluate(expression, dict(values)))


def _plain(value: object) -> Json:
    """Convert a result to JSON; timestamps and durations as the profile writes them."""
    if isinstance(value, dt.datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)
        epoch = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)
        delta = moment - epoch
        return str(Timestamp(_nanos(delta)))
    if isinstance(value, dt.timedelta):
        return str(Duration(_nanos(value)))
    if isinstance(value, bool | _celpy.celtypes.BoolType):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if isinstance(value, str):
        return str(value)
    if isinstance(value, list | tuple):
        items: list[object] = list(value)  # pyright: ignore[reportUnknownArgumentType]
        return [_plain(item) for item in items]
    if isinstance(value, dict):
        members: dict[object, object] = dict(value)  # pyright: ignore[reportUnknownArgumentType]
        return {str(key): _plain(item) for key, item in members.items()}
    if value is None:
        return None
    raise TypeError(f"not JSON: {value!r}")


def _nanos(delta: dt.timedelta) -> int:
    return (delta.days * 86400 + delta.seconds) * NANOS + delta.microseconds * 1000
