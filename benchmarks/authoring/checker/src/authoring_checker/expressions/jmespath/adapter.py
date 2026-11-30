"""JMESPath through the library jmespath, with a names-only check against JSON Schemas.

The library evaluates. It has no type checker, so `check_names` walks the syntax tree that
`jmespath.compile` produces and follows the paths whose context is known from the schemas. The
tree carries no positions, so a name is located by searching for it in the text.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from typing import Any

from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.celtypes import Type
from authoring_checker.expressions.common.diagnostics import Diagnostic, Json, diagnostic
from authoring_checker.expressions.common.names import NameChecker, element, root_type

_jmespath: Any = importlib.import_module("jmespath")

LIBRARY = "jmespath"

# Functions whose expression-reference argument is evaluated for each element of a list
# argument: the index of the list argument and of the reference.
_PER_ELEMENT = {"sort_by": (0, 1), "max_by": (0, 1), "min_by": (0, 1), "map": (1, 0)}


class JmespathError(Exception):
    """An error the library reported, at parsing or evaluation."""


def evaluate(expression: str, values: Mapping[str, Json]) -> Json:
    """Evaluate an expression against the document whose members are the scopes."""
    try:
        result: Any = _jmespath.search(expression, dict(values))
    except Exception as error:  # the library raises its own exception classes
        raise JmespathError(str(error)) from error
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
    raise JmespathError(f"the result {value!r} is not JSON")


def check_names(expression: str, schemas: Mapping[str, Json]) -> list[Diagnostic]:
    """Report the field names that the schemas do not have, without evaluating."""
    try:
        tree: Any = _jmespath.compile(expression).parsed
    except Exception as error:  # the library raises its own exception classes
        return [diagnostic("PGX001", f"JMESPath does not parse it: {error}", (0, len(expression)))]
    walker = _Walker(NameChecker(expression, []), expression)
    walker.walk(tree, root_type(schemas))
    return walker.names.diagnostics


class _Walker:
    def __init__(self, names: NameChecker, text: str) -> None:
        self.names = names
        self.text = text
        self.cursor = 0

    def locate(self, name: str) -> int:
        found = self.text.find(name, self.cursor)
        if found < 0:
            found = max(self.text.find(name), 0)
        self.cursor = found + len(name)
        return found

    def walk(self, node: object, context: Type | None) -> Type | None:
        """Walk a node evaluated in `context`; return the type of its value, if known."""
        kind, children, value = _parts(node)
        if not kind:
            return None
        if kind == "field":
            name = str(value)
            return self.names.field(context, name, self.locate(name), through_lists=False)
        if kind in ("subexpression", "pipe"):
            current = context
            for child in children:
                current = self.walk(child, current)
            return current
        if kind == "index_expression":
            left = self.walk(children[0], context)
            return element(left)
        if kind in ("current", "identity"):
            return context
        if kind == "slice":
            return context
        if kind == "projection":
            left = self.walk(children[0], context)
            right = self.walk(children[1], element(left))
            return None if right is None else t.ListT(right)
        if kind == "filter_projection":
            left = self.walk(children[0], context)
            item = element(left)
            self.walk(children[2], item)
            right = self.walk(children[1], item)
            return None if right is None else t.ListT(right)
        if kind == "flatten":
            inner = self.walk(children[0], context)
            nested = element(inner)
            return nested if isinstance(nested, t.ListT) else inner
        if kind == "value_projection":
            self.walk(children[0], context)
            self.walk(children[1], None)
            return None
        if kind == "function_expression" and str(value) in _PER_ELEMENT:
            list_index, ref_index = _PER_ELEMENT[str(value)]
            if len(children) == 2:
                items = self.walk(children[list_index], context)
                for child in _parts(children[ref_index])[1]:
                    self.walk(child, element(items))
                return None
        for child in children:
            self.walk(child, context)
        return None


def _parts(node: object) -> tuple[str, list[object], object]:
    """The type, the children and the value of a node of the tree, or an empty type."""
    if not isinstance(node, dict):
        return "", [], None
    members: dict[str, object] = dict(node)  # pyright: ignore[reportUnknownArgumentType]
    children = members.get("children")
    items: list[object] = list(children) if isinstance(children, list) else []  # pyright: ignore[reportUnknownArgumentType]
    return str(members.get("type", "")), items, members.get("value")
