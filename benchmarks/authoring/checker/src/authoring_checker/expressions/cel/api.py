"""The entry points of the CEL prototype: check and evaluate expressions and manifest strings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.celtypes import Type
from authoring_checker.expressions.cel.checker import check as check_node
from authoring_checker.expressions.cel.evaluator import (
    BindingError,
    EvaluationError,
    Value,
    bind,
    evaluate,
    to_json,
    to_string,
)
from authoring_checker.expressions.cel.nodes import Call, Ident, Index, Literal, Node, Select, is_plain_path
from authoring_checker.expressions.cel.parser import ParseError, parse
from authoring_checker.expressions.common.diagnostics import Diagnostic, Json, diagnostic
from authoring_checker.expressions.common.embedding import Embedded, EmbeddingError, Text, split, with_placeholder

type Schemas = Mapping[str, Json]


@dataclass
class Checked:
    """A checked expression: its tree, its type, and the diagnostics."""

    text: str
    node: Node | None
    type: Type
    diagnostics: list[Diagnostic] = field(default_factory=list[Diagnostic])

    @property
    def ok(self) -> bool:
        """Whether the expression is well-typed."""
        return self.node is not None and not self.diagnostics


def scope_types(schemas: Schemas) -> dict[str, Type]:
    """The type of each scope, from its JSON Schema."""
    return {name: t.from_schema(schema) for name, schema in schemas.items()}


def check(text: str, schemas: Schemas) -> Checked:
    """Parse and type-check an expression against the schemas of the scopes."""
    try:
        parsed = parse(text)
    except ParseError as error:
        return Checked(text, None, t.ERROR, [error.diagnostic])
    result = check_node(text, parsed.node, scope_types(schemas))
    undefined = [d for d in result.diagnostics if d.code == "PGX108"]
    recovered = [
        d
        for d in parsed.diagnostics
        if not any(u.start <= d.start and d.end <= u.end for u in undefined)
    ]
    diagnostics = [*recovered, *result.diagnostics]
    diagnostics.sort(key=lambda d: (d.start, d.code))
    return Checked(text, parsed.node, result.type, diagnostics)


@dataclass
class Outcome:
    """The result of evaluating: a JSON value, or the diagnostic of an error."""

    value: Json = None
    error: Diagnostic | None = None


def bind_scopes(schemas: Schemas, values: Mapping[str, Json]) -> dict[str, Value]:
    """Convert the values of the scopes to CEL values, raising PGX306 if one does not fit."""
    types = scope_types(schemas)
    bound: dict[str, Value] = {}
    for name, type_ in types.items():
        if name not in values:
            raise EvaluationError(
                diagnostic("PGX306", f"/{name}: the scope has no value", (0, 0), actual=name)
            )
        try:
            bound[name] = bind(values[name], type_, f"/{name}")
        except BindingError as error:
            raise EvaluationError(diagnostic("PGX306", str(error), (0, 0))) from error
    return bound


def run(checked: Checked, schemas: Schemas, values: Mapping[str, Json]) -> Outcome:
    """Evaluate a well-typed expression with the values of the scopes."""
    assert checked.ok and checked.node is not None
    try:
        bound = bind_scopes(schemas, values)
        return Outcome(to_json(evaluate(checked.node, bound), checked.node))
    except EvaluationError as error:
        return Outcome(error=error.diagnostic)


def run_value(checked: Checked, schemas: Schemas, values: Mapping[str, Json]) -> Value:
    """Evaluate and return the CEL value, raising EvaluationError on an error."""
    assert checked.node is not None
    return evaluate(checked.node, bind_scopes(schemas, values))


# Manifest strings.

_TEMPLATE_TYPES = (t.STRING, t.INT, t.DOUBLE, t.BOOL)


@dataclass
class ManifestChecked:
    """A checked manifest string."""

    value: str
    parts: list[Text | Checked]
    whole: bool
    schema: Json
    diagnostics: list[Diagnostic] = field(default_factory=list[Diagnostic])

    def to_json(self, pointer: str) -> list[Json]:
        """The diagnostics in the format of the specification."""
        return [d.to_json(pointer) for d in self.diagnostics]


def check_manifest_string(value: str, schemas: Schemas) -> ManifestChecked:
    """Check a manifest string: a whole value, a template or a literal."""
    try:
        parts = split(value)
    except EmbeddingError as error:
        return ManifestChecked(value, [], False, {}, [error.diagnostic])
    checked_parts: list[Text | Checked] = []
    diagnostics: list[Diagnostic] = []
    for part in parts.parts:
        if isinstance(part, Text):
            checked_parts.append(part)
            continue
        checked = check(part.expression, schemas)
        checked_parts.append(checked)
        placeholder = with_placeholder(value, part)
        diagnostics.extend(d.shifted(part.offset, placeholder) for d in checked.diagnostics)
        if not parts.whole and checked.ok and not _templatable(checked.type):
            diagnostics.append(
                diagnostic(
                    "PGX216",
                    f"A {t.name(checked.type)} cannot be put into a string.",
                    (part.offset, part.offset + len(part.expression)),
                    expected=["string", "int", "double", "bool"],
                    actual=t.name(checked.type),
                    fix="Convert the value explicitly, or select a field of it.",
                )
            )
    if parts.is_literal:
        schema: Json = {"type": "string", "const": value}
    elif parts.whole:
        only = checked_parts[0]
        assert isinstance(only, Checked)
        schema = _result_schema(only, schemas)
    else:
        schema = {"type": "string"}
    return ManifestChecked(value, checked_parts, parts.whole, schema, diagnostics)


def _templatable(found: Type) -> bool:
    return found in _TEMPLATE_TYPES or isinstance(found, t.EnumT)


def _result_schema(checked: Checked, schemas: Schemas) -> Json:
    """The schema of a whole value: the source schema for a plain path, otherwise derived."""
    if checked.ok and checked.node is not None and is_plain_path(checked.node):
        located = plain_path_schema(checked.node, schemas)
        if located is not None:
            return located
    return t.to_schema(checked.type)


def plain_path_schema(node: Node, schemas: Schemas) -> Json | None:
    """Follow a plain path through the schemas and return the schema it addresses."""

    steps: list[str | int] = []
    current: Node = node
    while not isinstance(current, Ident):
        if isinstance(current, Select):
            steps.append(current.field)
            current = current.operand
        elif isinstance(current, Index) and isinstance(current.index, Literal):
            key = current.index.value
            assert isinstance(key, str | int) and not isinstance(key, bool)
            steps.append(key)
            current = current.operand
        else:
            return None
    root = schemas.get(current.name)
    schema = root
    for step in reversed(steps):
        if not isinstance(schema, dict):
            return None
        schema = _resolve(schema, root)
        if isinstance(step, int):
            schema = schema.get("items")
        else:
            properties = schema.get("properties")
            additional = schema.get("additionalProperties")
            if isinstance(properties, dict) and step in properties:
                schema = properties[step]
            elif isinstance(additional, dict):
                schema = additional
            else:
                return None
    return _resolve(schema, root) if isinstance(schema, dict) else None


def _resolve(schema: dict[str, Json], root: Json) -> dict[str, Json]:
    ref = schema.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return schema
    target: Json = root
    for part in ref[2:].split("/"):
        if not isinstance(target, dict):
            return schema
        target = target.get(part)
    return target if isinstance(target, dict) else schema


def run_manifest_string(
    checked: ManifestChecked, schemas: Schemas, values: Mapping[str, Json]
) -> Outcome:
    """Evaluate a checked manifest string."""
    assert not checked.diagnostics
    if checked.whole:
        only = checked.parts[0]
        assert isinstance(only, Checked)
        return run(only, schemas, values)
    out: list[str] = []
    for part in checked.parts:
        if isinstance(part, Text):
            out.append(part.text)
            continue
        try:
            value = run_value(part, schemas, values)
        except EvaluationError as error:
            return Outcome(error=error.diagnostic)
        assert part.node is not None
        out.append(value if isinstance(value, str) else str(to_string(value, _CALL)))
    return Outcome("".join(out))


_CALL = Call(None, "string", (), 0, 0, 0)

__all__ = [
    "Checked",
    "Embedded",
    "ManifestChecked",
    "Outcome",
    "check",
    "check_manifest_string",
    "run",
    "run_manifest_string",
]
