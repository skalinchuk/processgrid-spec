"""Name checking against JSON Schemas, for languages that have no type checker of their own.

The adapters of JSONata and JMESPath walk the syntax tree of their library, follow the paths
whose context they can tell from the schemas, and report a field name that the schema of that
context does not have. This is a names-only check: it knows the shape of the data, not the
types of operators or functions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.celtypes import Type
from authoring_checker.expressions.common.diagnostics import Diagnostic, Json, closest, diagnostic, js, splice


def root_type(schemas: Mapping[str, Json]) -> Type:
    """The type of the document the expression is evaluated against: one field per scope."""
    return t.ObjectT(
        tuple((name, t.Field(t.from_schema(schema), True)) for name, schema in schemas.items())
    )


def element(found: Type | None) -> Type | None:
    """The type of the elements of a list, or None when it is not known."""
    if isinstance(found, t.NullableT):
        found = found.inner
    return found.elem if isinstance(found, t.ListT) else None


@dataclass
class NameChecker:
    """Collects the unknown names found while a tree is walked."""

    text: str
    diagnostics: list[Diagnostic]

    def field(
        self, context: Type | None, name: str, start: int, *, through_lists: bool
    ) -> Type | None:
        """The type of field `name` of a value of type `context`, reporting an unknown name.

        With `through_lists`, a list is looked through to its elements, as JSONata does when a
        path step meets an array.
        """
        if context is None:
            return None
        while True:
            if isinstance(context, t.NullableT):
                context = context.inner
            elif through_lists and isinstance(context, t.ListT):
                context = context.elem
            else:
                break
        span = (start, start + len(name))
        if isinstance(context, t.ObjectT):
            found = context.get(name)
            if found is None:
                self.unknown(name, context.names, span)
                return None
            return None if isinstance(found.type, t.Untyped) else found.type
        if isinstance(context, t.UnionT):
            names = sorted({key for _, v in context.variants for key in v.names})
            types = [v.get(name) for _, v in context.variants if v.get(name) is not None]
            if not types:
                self.unknown(name, names, span)
                return None
            first = types[0]
            assert first is not None
            return first.type
        if isinstance(context, t.MapT):
            return context.value
        if isinstance(context, t.ListT):
            self.diagnostics.append(
                diagnostic(
                    "PGX202",
                    f"'{name}' is selected from a list; the field of each element is selected "
                    "with a projection.",
                    span,
                    actual=name,
                )
            )
            return None
        if isinstance(context, t.Prim | t.EnumT):
            self.diagnostics.append(
                diagnostic(
                    "PGX202",
                    f"A {t.name(context)} has no fields; '{name}' cannot be selected.",
                    span,
                    actual=name,
                )
            )
        return None

    def unknown(self, name: str, names: list[str], span: tuple[int, int]) -> None:
        suggestion = closest(name, names)
        self.diagnostics.append(
            diagnostic(
                "PGX202",
                f"The field '{name}' does not exist"
                + (f"; did you mean '{suggestion}'?" if suggestion else "."),
                span,
                expected=js(sorted(names)),
                actual=name,
                fix=f"Replace '{name}' with '{suggestion}'." if suggestion else None,
                replacement=splice(self.text, span[0], span[1], suggestion) if suggestion else None,
            )
        )
