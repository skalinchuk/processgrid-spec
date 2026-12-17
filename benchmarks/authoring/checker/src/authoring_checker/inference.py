"""The kind of value a JSONata or JMESPath expression gives, where it can be told statically.

CEL has a type checker; the other two languages do not, so the type a position requires
(PGV023) is checked for them on what this module infers from the syntax tree of their library:
literals, comparisons, boolean operators, string concatenation and arithmetic, array and object
constructors, the functions whose result is of one kind, and plain paths whose schema the scope
gives. Anything else is not known statically, and the value is then checked where it is
evaluated, on every behaviour case.

A kind is one of `bool`, `number`, `string`, `timestamp` (a string of the format `date-time`),
`list`, `object` and `null`.
"""

from __future__ import annotations

import importlib
import re
from typing import Any, cast

from authoring_checker.jsondata import Json

_jsonata: Any = importlib.import_module("jsonata")
_jmespath_parser: Any = importlib.import_module("jmespath.parser")

_DATE_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"
)

REQUIRED_NAMES = {
    "bool": "bool",
    "list": "a list",
    "string": "string",
    "timestamp": "timestamp",
    "text": "string, int, double, bool or an enumeration of strings",
}

_JSONATA_BOOL = frozenset({"=", "!=", "<", ">", "<=", ">=", "in", "and", "or"})
_JSONATA_NUMBER = frozenset({"+", "-", "*", "/", "%"})
_JSONATA_FUNCTIONS = {
    "not": "bool",
    "exists": "bool",
    "boolean": "bool",
    "contains": "bool",
    "string": "string",
    "substring": "string",
    "substringBefore": "string",
    "substringAfter": "string",
    "uppercase": "string",
    "lowercase": "string",
    "trim": "string",
    "pad": "string",
    "join": "string",
    "replace": "string",
    "now": "timestamp",
    "count": "number",
    "sum": "number",
    "average": "number",
    "number": "number",
    "length": "number",
    "abs": "number",
    "floor": "number",
    "ceil": "number",
    "round": "number",
    "power": "number",
    "sqrt": "number",
    "millis": "number",
    "toMillis": "number",
}
_JMESPATH_FUNCTIONS = {
    "contains": "bool",
    "starts_with": "bool",
    "ends_with": "bool",
    "length": "number",
    "sum": "number",
    "avg": "number",
    "abs": "number",
    "ceil": "number",
    "floor": "number",
    "to_number": "number",
    "join": "string",
    "to_string": "string",
    "type": "string",
    "keys": "list",
    "values": "list",
    "sort": "list",
    "sort_by": "list",
    "to_array": "list",
}
_JMESPATH_LISTS = frozenset(
    {"multi_select_list", "projection", "filter_projection", "flatten", "value_projection"}
)


def kind_of_schema(schema: Json) -> str | None:
    """The kind of the values of a schema, when they all have one."""
    if not isinstance(schema, dict):
        return None
    if "const" in schema:
        return kind_of_value(schema["const"])
    found = schema.get("type")
    if found == "boolean":
        return "bool"
    if found in ("integer", "number"):
        return "number"
    if found == "string":
        return "timestamp" if schema.get("format") == "date-time" else "string"
    if found == "array":
        return "list"
    if found == "object":
        return "object"
    if found == "null":
        return "null"
    return None


def kind_of_value(value: Json) -> str:
    """The kind of a JSON value; a string is a `string` whatever it holds."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "list" if isinstance(value, list) else "object"


def fits(kind: str, required: str) -> bool:
    """Whether a value of a kind is accepted where a position requires a type."""
    if required == "timestamp":
        return kind == "timestamp"
    if required == "string":
        return kind in ("string", "timestamp")
    if required == "text":
        return kind in ("string", "timestamp", "number", "bool")
    return kind == required


# The schema of an inferred kind where the kind is one type of the profile.
_KIND_SCHEMAS: dict[str, Json] = {
    "bool": {"type": "boolean"},
    "string": {"type": "string"},
    "null": {"type": "null"},
}
_INTEGER_FUNCTIONS = {"jsonata": frozenset({"count", "length"}), "jmespath": frozenset({"length"})}


def schema_of(language: str, expression: str) -> Json | None:
    """The type of a JSONata or JMESPath expression as a schema, where it is one type.

    A boolean, a string or null; an integer for an integer literal; an integer with the minimum
    0 for the functions that count, as CEL's `size` is; a number for any other numeric literal.
    Otherwise None.
    """
    try:
        if language == "jsonata":
            node: Any = _jsonata.Jsonata(expression).ast
            literal = node.value if getattr(node, "type", None) == "number" else None
            function = str(getattr(getattr(node, "procedure", None), "value", ""))
            counts = getattr(node, "type", None) == "function"
            staged = bool(getattr(node, "stages", None) or getattr(node, "predicate", None))
        else:
            tree: Any = _jmespath_parser.Parser().parse(expression).parsed
            literal = tree.get("value") if tree.get("type") == "literal" else None
            function = str(tree.get("value", ""))
            counts = tree.get("type") == "function_expression"
            staged = False
    except Exception:  # a parse error is reported by the names-only check
        return None
    if staged:
        return None
    if counts and function in _INTEGER_FUNCTIONS.get(language, frozenset()):
        return {"type": "integer", "minimum": 0}
    if isinstance(literal, bool):
        return {"type": "boolean"}
    if isinstance(literal, int):
        return {"type": "integer"}
    if isinstance(literal, float):
        return {"type": "integer"} if literal.is_integer() else {"type": "number"}
    return _KIND_SCHEMAS.get(infer(language, expression, None) or "")


def kind_of_result(value: Json) -> str:
    """The kind of an evaluated value; a string that is an RFC 3339 date-time is a timestamp."""
    if isinstance(value, str) and _DATE_TIME.fullmatch(value):
        return "timestamp"
    return kind_of_value(value)


def infer(language: str, expression: str, schema: Json) -> str | None:
    """The kind of the value of an expression, or None when it is not known statically.

    `schema` is the schema of a plain path, when the expression is one.
    """
    if schema is not None:
        return kind_of_schema(schema)
    try:
        if language == "jsonata":
            return _jsonata_kind(_jsonata.Jsonata(expression).ast)
        if language == "jmespath":
            return _jmespath_kind(_jmespath_parser.Parser().parse(expression).parsed)
    except Exception:  # a parse error is reported by the names-only check
        return None
    return None


def _same(kinds: list[str | None]) -> str | None:
    first = kinds[0] if kinds else None
    return first if first is not None and all(k == first for k in kinds) else None


def _jsonata_kind(node: object) -> str | None:
    kind = getattr(node, "type", None)
    value = getattr(node, "value", None)
    if getattr(node, "stages", None) or getattr(node, "predicate", None):
        return None
    if kind == "string":
        return "string"
    if kind == "number":
        return "number"
    if kind == "value":
        return kind_of_value(value) if value is None or isinstance(value, bool) else None
    if kind == "binary":
        if value in _JSONATA_BOOL:
            return "bool"
        if value == "&":
            return "string"
        return "number" if value in _JSONATA_NUMBER else None
    if kind == "unary":
        return {"-": "number", "[": "list", "{": "object"}.get(str(value))
    if kind == "function":
        procedure = getattr(node, "procedure", None)
        return _JSONATA_FUNCTIONS.get(str(getattr(procedure, "value", "")))
    if kind == "condition":
        otherwise = getattr(node, "_else", None)
        if otherwise is None:
            return None
        return _same([_jsonata_kind(getattr(node, "then", None)), _jsonata_kind(otherwise)])
    if kind == "block":
        expressions: Any = getattr(node, "expressions", None) or []
        return _jsonata_kind(expressions[-1]) if expressions else None
    return None


def _jmespath_kind(tree: object) -> str | None:
    if not isinstance(tree, dict):
        return None
    node = cast("dict[str, Any]", tree)
    kind = node.get("type")
    children: list[Any] = node.get("children") or []
    if kind == "literal":
        return kind_of_value(node.get("value"))
    if kind in ("comparator", "not_expression"):
        return "bool"
    if kind in ("and_expression", "or_expression"):
        # Both return one of their operands, so the kind is known when both have it.
        return _same([_jmespath_kind(c) for c in children])
    if kind == "function_expression":
        return _JMESPATH_FUNCTIONS.get(str(node.get("value")))
    if kind == "subexpression" and children:
        # A path that ends in a projection gives a list.
        last = cast("dict[str, Any]", children[-1]) if isinstance(children[-1], dict) else {}
        return "list" if last.get("type") in _JMESPATH_LISTS else None
    if kind in _JMESPATH_LISTS:
        return "list"
    if kind == "multi_select_dict":
        return "object"
    return None
