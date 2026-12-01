"""Whether a JSON value is an instance of a schema of the type profile.

The assertions `accepts` and `rejects` of a task test the contract a solution declares — the input
type of a process, the payload type of a trigger — with values the prompt allows and values it
forbids. The schema is first made self-contained (`authoring_checker.types.inline`), so a
validator needs only the kinds of the [type profile](../../../../profiles/json-schema-profile.md):
anything, literals, unions, null, booleans, strings, numbers, arrays, records and maps. Numbers
are compared exactly, as decimals; a string's length counts code points; a pattern is a pattern of
the portable subset; the formats of the profile are asserted. A schema outside the profile is
reported, not guessed at.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation

from authoring_checker.expressions.cel.evaluator import portable_regex
from authoring_checker.jsondata import Json, json_equal


class SchemaError(Exception):
    """A schema that is not a self-contained schema of the type profile."""


_DATE = r"\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])"
_TIME = r"([01]\d|2[0-3]):[0-5]\d:([0-5]\d|60)(\.\d+)?([Zz]|[+-]([01]\d|2[0-3]):[0-5]\d)"
_DURATION = (
    r"P((\d+Y(\d+M(\d+D)?)?|\d+M(\d+D)?|\d+D)(T(\d+H(\d+M(\d+S)?)?|\d+M(\d+S)?|\d+S))?"
    r"|T(\d+H(\d+M(\d+S)?)?|\d+M(\d+S)?|\d+S)|\d+W)"
)
_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_OCTET = r"(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
FORMATS: Mapping[str, re.Pattern[str]] = {
    "date": re.compile(f"^{_DATE}$"),
    "time": re.compile(f"^{_TIME}$"),
    "date-time": re.compile(f"^{_DATE}[Tt]{_TIME}$"),
    "duration": re.compile(f"^{_DURATION}$"),
    "email": re.compile(r"^[^\s@]+@[^\s@]+$"),
    "uri": re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:[^\s]*$"),
    "uuid": re.compile(r"^[0-9A-Fa-f]{8}-([0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}$"),
    "ipv4": re.compile(f"^{_OCTET}(\\.{_OCTET}){{3}}$"),
    "ipv6": re.compile(r"^[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*$"),
    "hostname": re.compile(f"^{_LABEL}(\\.{_LABEL})*$"),
}
_ASSERTING = ("type", "const", "enum", "anyOf", "oneOf")


def _number(value: Json) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:  # pragma: no cover - every JSON number has a decimal form
        return None


def _type_of(value: Json) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    number = _number(value)
    return "integer" if number is not None and number == number.to_integral_value() else "number"


def problem(schema: Json, value: Json, where: str = "") -> str | None:
    """The first reason `value` is not an instance of `schema`, or None when it is one."""
    if not isinstance(schema, dict):
        raise SchemaError(f"{where or '/'}: a schema is an object")
    if "$ref" in schema:
        raise SchemaError(f"{where or '/'}: the schema is not self-contained")
    for union in ("anyOf", "oneOf"):
        branches = schema.get(union)
        if isinstance(branches, list):
            if any(problem(branch, value, where) is None for branch in branches):
                return None
            return f"{where or '/'} matches no branch of the union"
    if not any(key in schema for key in _ASSERTING):
        return None
    if "const" in schema and not json_equal(schema["const"], value):
        return f"{where or '/'} is not {schema['const']!r}"
    enum = schema.get("enum")
    if isinstance(enum, list) and not any(json_equal(item, value) for item in enum):
        return f"{where or '/'} is not one of the values of enum"
    declared = schema.get("type")
    if declared is None:
        return None
    types = declared if isinstance(declared, list) else [declared]
    actual = _type_of(value)
    if actual not in types and not (actual == "integer" and "number" in types):
        return f"{where or '/'} is {actual}, not {' or '.join(str(t) for t in types)}"
    if actual == "null":
        return None
    if actual == "string":
        return _string(schema, str(value), where)
    if actual in ("integer", "number"):
        return _numeric(schema, value, where)
    if actual == "array":
        assert isinstance(value, list)
        return _array(schema, value, where)
    if actual == "object":
        assert isinstance(value, dict)
        return _object(schema, value, where)
    return None


def _string(schema: Mapping[str, Json], value: str, where: str) -> str | None:
    length = len(value)
    low, high = schema.get("minLength"), schema.get("maxLength")
    if isinstance(low, int) and length < low:
        return f"{where or '/'} is shorter than {low}"
    if isinstance(high, int) and length > high:
        return f"{where or '/'} is longer than {high}"
    pattern = schema.get("pattern")
    if isinstance(pattern, str) and re.search(portable_regex(pattern), value) is None:
        return f"{where or '/'} does not match {pattern}"
    form = schema.get("format")
    if isinstance(form, str):
        if form not in FORMATS:
            raise SchemaError(f"{where or '/'}: '{form}' is not a format of the profile")
        if FORMATS[form].match(value) is None:
            return f"{where or '/'} is not a {form}"
    return None


def _numeric(schema: Mapping[str, Json], value: Json, where: str) -> str | None:
    number = _number(value)
    assert number is not None
    for keyword, words in (
        ("minimum", "less than"),
        ("maximum", "greater than"),
        ("exclusiveMinimum", "not greater than"),
        ("exclusiveMaximum", "not less than"),
    ):
        bound = _number(schema.get(keyword))
        if bound is None:
            continue
        fails = {
            "minimum": number < bound,
            "maximum": number > bound,
            "exclusiveMinimum": number <= bound,
            "exclusiveMaximum": number >= bound,
        }[keyword]
        if fails:
            return f"{where or '/'} is {words} {schema[keyword]}"
    step = _number(schema.get("multipleOf"))
    if step is not None and number % step != 0:
        return f"{where or '/'} is not a multiple of {schema['multipleOf']}"
    return None


def _array(schema: Mapping[str, Json], value: list[Json], where: str) -> str | None:
    low, high = schema.get("minItems"), schema.get("maxItems")
    if isinstance(low, int) and len(value) < low:
        return f"{where or '/'} has fewer than {low} items"
    if isinstance(high, int) and len(value) > high:
        return f"{where or '/'} has more than {high} items"
    prefix = schema.get("prefixItems")
    prefix = prefix if isinstance(prefix, list) else []
    items = schema.get("items", {})
    for index, item in enumerate(value):
        if index < len(prefix):
            found = problem(prefix[index], item, f"{where}/{index}")
        elif items is False:
            return f"{where or '/'} has more than {len(prefix)} items"
        else:
            found = problem(items, item, f"{where}/{index}")
        if found is not None:
            return found
    if schema.get("uniqueItems") is True:
        for index, item in enumerate(value):
            if any(json_equal(item, other) for other in value[:index]):
                return f"{where or '/'} has an item twice"
    return None


def _object(schema: Mapping[str, Json], value: dict[str, Json], where: str) -> str | None:
    properties = schema.get("properties")
    properties = properties if isinstance(properties, dict) else {}
    required = schema.get("required")
    for name in required if isinstance(required, list) else []:
        if str(name) not in value:
            return f"{where or '/'} has no member '{name}'"
    additional = schema.get("additionalProperties", True)
    names = schema.get("propertyNames")
    for name, member in value.items():
        if names is not None:
            found = problem({"type": "string", **names} if isinstance(names, dict) else names, name)
            if found is not None:
                return f"{where or '/'} has the member '{name}', which is not a valid name"
        if name in properties:
            found = problem(properties[name], member, f"{where}/{name}")
        elif additional is False:
            return f"{where or '/'} has the member '{name}', which is not allowed"
        elif isinstance(additional, dict):
            found = problem(additional, member, f"{where}/{name}")
        else:
            found = None
        if found is not None:
            return found
    return None
