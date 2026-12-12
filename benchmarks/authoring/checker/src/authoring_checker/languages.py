"""The three expression languages behind one interface: check and evaluate a manifest string.

CEL is checked with the full type checker of the prototype. JSONata and JMESPath have no type
checker; they are checked with the names-only check of their adapters, which follows the paths
whose context the schemas give and reports a field name the schema does not have. In all three
the scopes are the variables of the expression; for JSONata and JMESPath they are the members of
the document the expression is evaluated against, so that `input.x` reads the same everywhere.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from authoring_checker import celext, jsonataext
from authoring_checker.bounds import bounded_schema
from authoring_checker.expressions.cel import api as cel
from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.nodes import Node, is_plain_path
from authoring_checker.expressions.cel.parser import ParseError, parse
from authoring_checker.expressions.cel.values import format_double
from authoring_checker.expressions.common.diagnostics import Diagnostic
from authoring_checker.expressions.common.embedding import (
    Embedded,
    EmbeddingError,
    Text,
    split,
    with_placeholder,
)
from authoring_checker.expressions.jmespath import adapter as jmespath
from authoring_checker.expressions.jsonata import adapter as jsonata
from authoring_checker.jsondata import Json

# The functions of the extension libraries the profile adopts, on top of the prototype.
celext.install()

LANGUAGES = ("cel", "jsonata", "jmespath")

# The libraries that check and evaluate each language in this checker.
IMPLEMENTATIONS = {
    "cel": "in-house prototype of the restricted CEL profile: parser, type checker, evaluator",
    "jsonata": f"{jsonata.LIBRARY} 0.7.2, with the names-only check against the schemas",
    "jmespath": f"{jmespath.LIBRARY} 1.1.0, with the names-only check against the schemas",
}

type Schemas = Mapping[str, Json]


@dataclass
class Checked:
    """A checked manifest string.

    `diagnostics` are relative to the manifest string. `schema` is the type of a whole value as
    a schema, when it is known: for CEL the type of the expression, for the other languages the
    schema a plain path addresses. `expression_type` is the CEL type of a whole value.
    """

    value: str
    whole: bool
    literal: bool
    parts: list[Text | Embedded]
    diagnostics: list[Diagnostic] = field(default_factory=list[Diagnostic])
    schema: Json = None
    expression_type: t.Type | None = None
    plain_path: bool = False
    state: object = None


class ExpressionError(Exception):
    """The evaluation of an expression ended in an error."""


def split_string(value: str) -> tuple[list[Text | Embedded], bool, Diagnostic | None]:
    """Split a manifest string; return the parts, whether it is a whole value, and an error."""
    try:
        parts = split(value)
    except EmbeddingError as error:
        return [], False, error.diagnostic
    return list(parts.parts), parts.whole, None


def plain_path_node(expression: str) -> Node | None:
    """The tree of an expression that is a plain path in the syntax all three languages share."""
    try:
        parsed = parse(expression)
    except ParseError:
        return None
    if parsed.diagnostics or not is_plain_path(parsed.node):
        return None
    return parsed.node


class Language:
    """The interface of a language."""

    name: str = ""

    def check(self, value: str, schemas: Schemas) -> Checked:
        """Check a manifest string against the schemas of its scopes, without evaluating."""
        raise NotImplementedError

    def evaluate(self, checked: Checked, schemas: Schemas, values: Mapping[str, Json]) -> Json:
        """Evaluate a checked manifest string; raise ExpressionError on an error."""
        raise NotImplementedError

    def parse_only(self, value: str) -> list[Diagnostic]:
        """The syntax errors of a manifest string whose scope is not known."""
        raise NotImplementedError


class Cel(Language):
    """The restricted CEL profile, through the prototype."""

    name = "cel"

    def check(self, value: str, schemas: Schemas) -> Checked:
        found = cel.check_manifest_string(value, schemas)
        parts, _, _ = split_string(value)
        out = Checked(value, found.whole, not any(isinstance(p, Embedded) for p in parts), parts)
        out.diagnostics = list(found.diagnostics)
        out.state = found
        if found.whole and found.parts and isinstance(found.parts[0], cel.Checked):
            only = found.parts[0]
            out.expression_type = only.type
            out.plain_path = only.node is not None and is_plain_path(only.node)
            if out.plain_path and only.node is not None:
                out.schema = cel.plain_path_schema(only.node, schemas)
            if out.schema is None and only.ok and only.node is not None:
                out.schema = bounded_schema(only.node, schemas)
            if out.schema is None and only.ok:
                out.schema = found.schema
        return out

    def evaluate(self, checked: Checked, schemas: Schemas, values: Mapping[str, Json]) -> Json:
        state = checked.state
        assert isinstance(state, cel.ManifestChecked)
        outcome = cel.run_manifest_string(state, schemas, values)
        if outcome.error is not None:
            raise ExpressionError(f"{outcome.error.code}: {outcome.error.message}")
        return outcome.value

    def parse_only(self, value: str) -> list[Diagnostic]:
        parts, _, error = split_string(value)
        if error is not None:
            return [error]
        out: list[Diagnostic] = []
        for part in parts:
            if isinstance(part, Embedded):
                try:
                    parsed = parse(part.expression)
                except ParseError as failure:
                    found: list[Diagnostic] = [failure.diagnostic]
                else:
                    found = list(parsed.diagnostics)
                placeholder = with_placeholder(value, part)
                out.extend(d.shifted(part.offset, placeholder) for d in found)
        return out


class _Library(Language):
    """JSONata or JMESPath, through its library and the names-only check of its adapter."""

    def __init__(
        self,
        name: str,
        check_names: Callable[[str, Schemas], list[Diagnostic]],
        evaluate: Callable[[str, Mapping[str, Json]], Json],
        error: type[Exception],
    ) -> None:
        self.name = name
        self._check_names = check_names
        self._evaluate = evaluate
        self._error = error

    def check(self, value: str, schemas: Schemas) -> Checked:
        parts, whole, error = split_string(value)
        literal = not any(isinstance(p, Embedded) for p in parts)
        out = Checked(value, whole, literal and error is None, parts)
        if error is not None:
            out.diagnostics = [error]
            return out
        for part in parts:
            if isinstance(part, Embedded):
                placeholder = with_placeholder(value, part)
                out.diagnostics.extend(
                    d.shifted(part.offset, placeholder)
                    for d in self._check_names(part.expression, schemas)
                )
        if whole and isinstance(parts[0], Embedded):
            node = plain_path_node(parts[0].expression)
            if node is not None:
                out.plain_path = True
                out.schema = cel.plain_path_schema(node, schemas)
        return out

    def parse_only(self, value: str) -> list[Diagnostic]:
        found = self.check(value, {})
        # Against no scopes every name is unknown: only the syntax errors are kept.
        return [d for d in found.diagnostics if d.code != "PGX202"]

    def evaluate(self, checked: Checked, schemas: Schemas, values: Mapping[str, Json]) -> Json:
        results: list[Json] = []
        for part in checked.parts:
            if isinstance(part, Embedded):
                try:
                    results.append(self._evaluate(part.expression, values))
                except self._error as failure:
                    raise ExpressionError(str(failure)) from failure
        if checked.whole:
            return results[0]
        out: list[str] = []
        embedded = iter(results)
        for part in checked.parts:
            out.append(part.text if isinstance(part, Text) else _interpolate(next(embedded)))
        return "".join(out)


def _interpolate(value: Json) -> str:
    """The text of a value embedded in a template, as the CEL profile converts it."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return format_double(value)
    raise ExpressionError(
        f"a value of type {type(value).__name__} cannot be put into a string; "
        "only strings, numbers and booleans can"
    )


LANGUAGE_BY_NAME: dict[str, Language] = {
    "cel": Cel(),
    "jsonata": _Library("jsonata", jsonataext.check_names, jsonata.evaluate, jsonata.JsonataError),
    "jmespath": _Library(
        "jmespath", jmespath.check_names, jmespath.evaluate, jmespath.JmespathError
    ),
}


def language(name: str) -> Language:
    """The language of that name."""
    return LANGUAGE_BY_NAME[name]
