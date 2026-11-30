"""JSONata through the library jsonata-python, with a names-only check against JSON Schemas.

The library evaluates. It has no type checker, so `check_names` walks the syntax tree the
library's parser produces and follows the paths whose context is known from the schemas.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from typing import Any

from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.celtypes import Type
from authoring_checker.expressions.common.diagnostics import Diagnostic, Json, diagnostic
from authoring_checker.expressions.common.names import NameChecker, element, root_type

_jsonata: Any = importlib.import_module("jsonata")

LIBRARY = "jsonata-python"


class JsonataError(Exception):
    """An error the library reported, at parsing or evaluation."""


def evaluate(expression: str, values: Mapping[str, Json]) -> Json:
    """Evaluate an expression against the document whose members are the scopes."""
    try:
        compiled: Any = _jsonata.Jsonata(expression)
        result: Any = compiled.evaluate(dict(values))
    except Exception as error:  # the library raises its own exception classes
        raise JsonataError(str(error)) from error
    return _plain(result)


def _plain(value: object) -> Json:
    if isinstance(value, list):
        items: list[Any] = list(value)  # pyright: ignore[reportUnknownArgumentType]
        return [_plain(item) for item in items]
    if isinstance(value, dict):
        members: dict[Any, Any] = dict(value)  # pyright: ignore[reportUnknownArgumentType]
        return {str(key): _plain(item) for key, item in members.items()}
    if value is None or isinstance(value, bool | int | float | str):
        return value
    raise JsonataError(f"the result {value!r} is not JSON")


def check_names(expression: str, schemas: Mapping[str, Json]) -> list[Diagnostic]:
    """Report the field names that the schemas do not have, without evaluating."""
    try:
        tree: Any = _jsonata.Jsonata(expression).ast
    except Exception as error:  # the library raises its own exception classes
        return [diagnostic("PGX001", f"JSONata does not parse it: {error}", (0, len(expression)))]
    walker = _Walker(NameChecker(expression, []))
    walker.walk(tree, root_type(schemas))
    return walker.names.diagnostics


class _Walker:
    def __init__(self, names: NameChecker) -> None:
        self.names = names

    def walk(self, node: object, context: Type | None) -> Type | None:
        """Walk a node evaluated in `context`; return the type of its value, if known."""
        if node is None:
            return None
        kind: Any = getattr(node, "type", None)
        if kind == "path":
            current = context
            for step in _children(node, "steps"):
                current = self.step(step, current)
            return current
        if kind == "name":
            return self.step(node, context)
        if kind == "variable":
            # `$` alone is the context; any other variable is not followed.
            return context if getattr(node, "value", None) == "" else None
        if kind == "lambda":
            self.walk(getattr(node, "body", None), None)
            return None
        for attribute in ("lhs", "rhs", "expression", "condition", "then", "_else", "procedure"):
            self.walk(getattr(node, attribute, None), context)
        for attribute in ("expressions", "arguments", "steps", "stages"):
            for child in _children(node, attribute):
                self.walk(child, context)
        for pair in _children(node, "lhs_object"):
            members: list[object] = (
                list(pair)  # pyright: ignore[reportUnknownArgumentType]
                if isinstance(pair, list | tuple)
                else [pair]
            )
            for child in members:
                self.walk(child, context)
        for stage in _children(node, "predicate"):
            self.walk(getattr(stage, "expr", None), context)
        return None

    def step(self, step: object, context: Type | None) -> Type | None:
        kind: Any = getattr(step, "type", None)
        if kind == "name":
            value = str(getattr(step, "value", ""))
            position = int(getattr(step, "position", len(value)))
            found = self.names.field(context, value, position - len(value), through_lists=True)
        else:
            self.walk(step, context)
            found = None
        for stage in [*_children(step, "stages"), *_children(step, "predicate")]:
            expr: Any = getattr(stage, "expr", None)
            if getattr(expr, "type", None) != "number":
                self.walk(expr, element(found) or _unlist(found))
        return found


def _unlist(found: Type | None) -> Type | None:
    while isinstance(found, t.NullableT | t.ListT):
        found = found.inner if isinstance(found, t.NullableT) else found.elem
    return found


def _children(node: object, attribute: str) -> list[Any]:
    value: Any = getattr(node, attribute, None)
    if isinstance(value, list):
        out: list[Any] = list(value)  # pyright: ignore[reportUnknownArgumentType]
        return out
    return []
