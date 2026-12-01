"""Whether a JSON value is valid against a self-contained schema of the type profile.

Used to compare the values a task's behaviour cases give with the types the checked package
declares for them. The keywords of the profile are applied as the profile defines them, with
numbers compared exactly and `pattern` read as a portable regular expression. A `format` is not
asserted, and a schema that still holds a `$ref` accepts every value there: the types the
checker builds are self-contained, so neither occurs in what it compares.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

from authoring_checker.expressions.cel.evaluator import portable_regex
from authoring_checker.jsondata import Json, child, json_equal


@dataclass(frozen=True)
class Problem:
    """Where a value is not valid against a schema, and why."""

    pointer: str
    reason: str


def problem(value: Json, schema: Json, pointer: str = "") -> Problem | None:
    """The first place where `value` is not valid against `schema`, or None when it is."""
    if schema is False:
        return Problem(pointer, "no value is allowed here")
    if not isinstance(schema, dict) or "$ref" in schema:
        return None
    if "const" in schema and not json_equal(value, schema["const"]):
        return Problem(pointer, f"the value must be {_render(schema['const'])}")
    allowed = schema.get("enum")
    if isinstance(allowed, list) and not any(json_equal(value, a) for a in allowed):
        return Problem(pointer, f"the value must be one of {_render(allowed)}")
    branches = schema.get("anyOf")
    if isinstance(branches, list):
        found = [problem(value, branch, pointer) for branch in branches]
        if all(f is not None for f in found):
            return found[0] if len(found) == 1 else Problem(pointer, "no branch of the union fits")
    types = schema.get("type")
    names = [types] if isinstance(types, str) else types if isinstance(types, list) else None
    if names is not None and not any(_has_type(value, str(n)) for n in names):
        return Problem(
            pointer, f"the value is {_json_type(value)}, not {' or '.join(map(str, names))}"
        )
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return _number(Fraction(str(value)), schema, pointer)
    if isinstance(value, str):
        return _string(value, schema, pointer)
    if isinstance(value, list):
        return _array(value, schema, pointer)
    return _object(value, schema, pointer)


def _render(value: Json) -> str:
    import json  # noqa: PLC0415

    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_type(value: Json) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer()):
        return "an integer"
    if isinstance(value, float):
        return "a number"
    if isinstance(value, str):
        return "a string"
    return "an array" if isinstance(value, list) else "an object"


def _has_type(value: Json, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return not isinstance(value, bool) and (
            isinstance(value, int) or (isinstance(value, float) and value.is_integer())
        )
    if name == "number":
        return not isinstance(value, bool) and isinstance(value, int | float)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    return name == "object" and isinstance(value, dict)


def _fraction(bound: Json) -> Fraction | None:
    if isinstance(bound, bool) or not isinstance(bound, int | float):
        return None
    return Fraction(str(bound))


def _number(value: Fraction, schema: dict[str, Json], pointer: str) -> Problem | None:
    checks: tuple[tuple[str, Callable[[Fraction], bool], str], ...] = (
        ("minimum", lambda b: value >= b, "at least"),
        ("exclusiveMinimum", lambda b: value > b, "greater than"),
        ("maximum", lambda b: value <= b, "at most"),
        ("exclusiveMaximum", lambda b: value < b, "less than"),
    )
    for keyword, holds, words in checks:
        bound = _fraction(schema.get(keyword))
        if bound is not None and not holds(bound):
            return Problem(pointer, f"the value must be {words} {schema[keyword]}")
    step = _fraction(schema.get("multipleOf"))
    if step is not None and step != 0 and (value / step).denominator != 1:
        return Problem(pointer, f"the value must be a multiple of {schema['multipleOf']}")
    return None


def _string(value: str, schema: dict[str, Json], pointer: str) -> Problem | None:
    length = len(value)
    low, high = schema.get("minLength"), schema.get("maxLength")
    if isinstance(low, int) and length < low:
        return Problem(pointer, f"the string must have at least {low} characters")
    if isinstance(high, int) and length > high:
        return Problem(pointer, f"the string must have at most {high} characters")
    pattern = schema.get("pattern")
    if isinstance(pattern, str) and re.search(portable_regex(pattern), value) is None:
        return Problem(pointer, f"the string must match the pattern {_render(pattern)}")
    return None


def _array(value: list[Json], schema: dict[str, Json], pointer: str) -> Problem | None:
    low, high = schema.get("minItems"), schema.get("maxItems")
    if isinstance(low, int) and len(value) < low:
        return Problem(pointer, f"the array must have at least {low} items")
    if isinstance(high, int) and len(value) > high:
        return Problem(pointer, f"the array must have at most {high} items")
    prefix = schema.get("prefixItems")
    prefix = prefix if isinstance(prefix, list) else []
    rest = schema.get("items", True)
    for index, item in enumerate(value):
        found = problem(item, prefix[index] if index < len(prefix) else rest, child(pointer, index))
        if found is not None:
            return found
    if schema.get("uniqueItems") is True:
        for index, item in enumerate(value):
            if any(json_equal(item, other) for other in value[:index]):
                return Problem(child(pointer, index), "the items of the array must be unique")
    return None


def _object(value: dict[str, Json], schema: dict[str, Json], pointer: str) -> Problem | None:
    properties = schema.get("properties")
    properties = properties if isinstance(properties, dict) else {}
    required = schema.get("required")
    for name in required if isinstance(required, list) else []:
        if isinstance(name, str) and name not in value:
            return Problem(pointer, f"the member '{name}' is required")
    names = schema.get("propertyNames")
    extra = schema.get("additionalProperties", True)
    for name, item in value.items():
        where = child(pointer, name)
        if isinstance(names, dict):
            key = problem(name, {"type": "string", **names}, where)
            if key is not None:
                return Problem(where, f"the name '{name}' is not allowed: {key.reason}")
        if name in properties:
            found = problem(item, properties[name], where)
        elif extra is False:
            found = Problem(where, f"the member '{name}' is not declared")
        else:
            found = problem(item, extra, where)
        if found is not None:
            return found
    return None
