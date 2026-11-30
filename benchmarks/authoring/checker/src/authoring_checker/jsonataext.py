"""The names-only check of JSONata, extended to follow paths from `$$` and `$`.

The adapter of the expression spike follows a path from the context but not from the root of
the document, `$$`, which a predicate or a lambda uses to read a scope: in
`input.samples[grams >= $$.input.minimumGrams]` the name `minimumGrams` was not checked. The
walker below extends the adapter's, without changing it, so that a path that begins with `$$`
is followed from the document of the scopes and one that begins with `$` from the context.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from authoring_checker.expressions.cel.celtypes import Type
from authoring_checker.expressions.common.diagnostics import Diagnostic, Json, diagnostic
from authoring_checker.expressions.common.names import NameChecker, element, root_type
from authoring_checker.expressions.jsonata import adapter
from authoring_checker.expressions.jsonata.adapter import (
    _children,  # pyright: ignore[reportPrivateUsage]
    _unlist,  # pyright: ignore[reportPrivateUsage]
    _Walker,  # pyright: ignore[reportPrivateUsage]
)


class RootedWalker(_Walker):
    """The adapter's walker, which also knows the type of the root of the document."""

    def __init__(self, names: NameChecker, root: Type) -> None:
        super().__init__(names)
        self.root = root

    def walk(self, node: object, context: Type | None) -> Type | None:
        if getattr(node, "type", None) == "variable" and getattr(node, "value", None) == "$":
            return self.root
        return super().walk(node, context)

    def step(self, step: object, context: Type | None) -> Type | None:
        value: Any = getattr(step, "value", None)
        if getattr(step, "type", None) != "variable" or value not in ("$", ""):
            return super().step(step, context)
        found = self.root if value == "$" else context
        for stage in [*_children(step, "stages"), *_children(step, "predicate")]:
            expr: Any = getattr(stage, "expr", None)
            if getattr(expr, "type", None) != "number":
                self.walk(expr, element(found) or _unlist(found))
        return found


def check_names(expression: str, schemas: Mapping[str, Json]) -> list[Diagnostic]:
    """Report the field names that the schemas do not have, without evaluating."""
    try:
        tree: Any = adapter._jsonata.Jsonata(expression).ast  # pyright: ignore[reportPrivateUsage]
    except Exception as error:  # the library raises its own exception classes
        return [diagnostic("PGX001", f"JSONata does not parse it: {error}", (0, len(expression)))]
    root = root_type(schemas)
    walker = RootedWalker(NameChecker(expression, []), root)
    walker.walk(tree, root)
    return walker.names.diagnostics
