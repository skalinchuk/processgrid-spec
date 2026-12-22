"""The protocol between the checker and the engine: one JSON object per line, each way.

A request is ``{"id": ID, "function": NAME, "given": VALUE}``. ``NAME`` is one of:

- ``describe``: no ``given``; the answer is ``{"engine": "processgrid", "version": V}``, the
  version of the engine installed in this environment;
- ``validate``, ``evaluate`` and ``scopes``: the functions of ``processgrid.checking``, called
  with ``given``, the ``given`` of a conformance case;
- ``admits``: ``given`` is ``{"schema": S, "value": V}``, a self-contained type and a value; the
  answer is ``{"valid": B, "diagnostics": [...]}``, whether the engine's validation of values
  against a type admits ``V`` under ``S``, with its diagnostics (pointers into ``V``). It is the
  validation the engine applies to the values of a manifest, its portable patterns included, so
  that the checker never matches a pattern of a solution itself.

The answer is one line, ``{"id": ID, "result": VALUE}``, or ``{"id": ID, "error": {"kind": K,
"message": M}}``: ``rejected`` when the engine raised ``ValueError`` (the case format rejects the
``given``), ``request`` when the line is not a request (``id`` is then ``null`` when it cannot be
read). A number with a fraction or an exponent is read as a ``decimal.Decimal`` and written back
exactly, so no number passes through a binary float. The server answers in order and ends at the
end of its input; anything the engine raises other than ``ValueError`` ends it with status 1.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from decimal import Decimal
from importlib import metadata
from typing import Any, TextIO, cast

from processgrid import _spec, checking

type Json = bool | int | Decimal | str | list[Json] | dict[str, Json] | None

ENGINE = "processgrid"


def _validate(given: Json) -> Json:
    return cast("Json", checking.validate(cast("Any", given)))


def _evaluate(given: Json) -> Json:
    return cast("Json", checking.evaluate(cast("Any", given)))


def _scopes(given: Json) -> Json:
    return cast("Json", checking.scopes(cast("Any", given)))


TYPE_URI = "urn:processgrid:benchmark:type"
"""The name the type of ``admits`` is given: a type is self-contained, so nothing refers to it."""


def _admits(given: Json) -> Json:
    if not isinstance(given, dict) or set(given) != {"schema", "value"}:
        raise ValueError("the given of admits is an object of a schema and a value")
    schema = given["schema"]
    if not isinstance(schema, dict | bool):
        raise ValueError("the schema of admits is an object or a boolean")
    found = _spec.schema_set().validate_value(given["value"], {TYPE_URI: schema}, TYPE_URI)
    if found is None:
        raise ValueError("the schema of admits has a reference that does not resolve")
    return {
        "valid": not found,
        "diagnostics": [cast("Json", diagnostic.to_json()) for diagnostic in found],
    }


def _describe(_given: Json) -> Json:
    return {"engine": ENGINE, "version": metadata.version(ENGINE)}


FUNCTIONS: dict[str, Callable[[Json], Json]] = {
    "describe": _describe,
    "validate": _validate,
    "evaluate": _evaluate,
    "scopes": _scopes,
    "admits": _admits,
}


class RequestError(ValueError):
    """A line that is not a request of the protocol."""


def loads(text: str) -> Json:
    """Read JSON text, with every number that is not an integer as a decimal."""
    return cast("Json", json.loads(text, parse_float=Decimal))


def dumps(value: object) -> str:
    """Write JSON data on one line, decimals exactly."""
    if value is None or isinstance(value, bool | int | str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise TypeError(f"{value} is not a JSON number")
        return str(value)
    if isinstance(value, list | tuple):
        items = cast("list[object] | tuple[object, ...]", value)
        return "[" + ",".join(dumps(item) for item in items) + "]"
    if isinstance(value, dict):
        members = cast("dict[object, object]", value)
        return (
            "{"
            + ",".join(
                f"{json.dumps(str(k), ensure_ascii=False)}:{dumps(v)}" for k, v in members.items()
            )
            + "}"
        )
    raise TypeError(f"a {type(value).__name__} is not JSON data")


def answer(line: str) -> dict[str, object]:
    """The answer to one line of the input."""
    try:
        request = loads(line)
    except json.JSONDecodeError as error:
        return {"id": None, "error": {"kind": "request", "message": f"not JSON: {error}"}}
    if not isinstance(request, dict):
        return {"id": None, "error": {"kind": "request", "message": "a request is an object"}}
    ident = request.get("id")
    name = request.get("function")
    if not isinstance(name, str) or name not in FUNCTIONS:
        message = f"unknown function {name!r}; one of {', '.join(sorted(FUNCTIONS))}"
        return {"id": ident, "error": {"kind": "request", "message": message}}
    try:
        result = FUNCTIONS[name](request.get("given"))
    except ValueError as error:
        return {"id": ident, "error": {"kind": "rejected", "message": str(error)}}
    return {"id": ident, "result": result}


def serve(source: TextIO, sink: TextIO) -> int:
    """Answer every line of ``source`` on ``sink``; return the number of requests answered."""
    count = 0
    for line in source:
        if not line.strip():
            continue
        sink.write(dumps(answer(line)) + "\n")
        sink.flush()
        count += 1
    return count


def main() -> int:
    """Serve standard input on standard output."""
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    serve(sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
