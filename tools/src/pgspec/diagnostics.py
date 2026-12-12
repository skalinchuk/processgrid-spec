"""Schema violations as diagnostics: a code and the JSON pointer of the instance location.

The mapping from JSON Schema keyword to code is data (``schemas/common/schema-diagnostics.json``).
The reduction of a validation outcome to a set of diagnostics implements the rules of
``docs/diagnostics.md``, section "Diagnostics of a schema violation".
"""

import json
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from jsonschema.exceptions import ValidationError

# The class of `Registry.resolver()`; the package exports it from no public module.
from referencing._core import Resolver
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012, Schema

from pgspec.config import DIAGNOSTIC_CODE_PATTERN, DIAGNOSTICS_PATH
from pgspec.documents import DocumentError, JsonValue, json_equal, load_document, pointer_of
from pgspec.findings import Code, Finding

_CODE = re.compile(DIAGNOSTIC_CODE_PATTERN)
_BRANCHING = ("anyOf", "oneOf")
# Keywords whose value maps names to schemas: a name after one of them is not a keyword.
_NAME_MAPS = ("properties", "patternProperties", "$defs", "dependentSchemas")
# How many `$ref` and `allOf` steps are followed when a branch of a union is inspected.
_INCLUSION_DEPTH = 16

type SchemaResolver = Resolver[Schema]


@dataclass(frozen=True, order=True)
class Diagnostic:
    """One schema violation: where in the instance, and which code."""

    pointer: str
    code: str
    message: str = field(default="", compare=False)
    # What the rule requires at the location, where the definition of the code fixes it.
    expected: str | None = field(default=None, compare=False)
    # A suggested correction: the `fix` member of the diagnostic format.
    fix: dict[str, JsonValue] | None = field(default=None, compare=False)

    def as_record(self) -> dict[str, JsonValue]:
        """Return the code and pointer as plain data."""
        return {"code": self.code, "pointer": self.pointer}


@dataclass(frozen=True)
class DiagnosticTable:
    """Codes for JSON Schema keywords, with a fallback for any other keyword."""

    keywords: Mapping[str, str]
    fallback: str
    titles: Mapping[str, str]

    def code_for(self, keyword: str | None) -> str:
        """Return the code of ``keyword``; ``None`` stands for a ``false`` schema."""
        return self.fallback if keyword is None else self.keywords.get(keyword, self.fallback)


class TableError(Exception):
    """The diagnostics table is missing or malformed."""

    def __init__(self, findings: list[Finding]) -> None:
        super().__init__(f"{len(findings)} problem(s) in the diagnostics table")
        self.findings = findings


def _table_problem(pointer: str, message: str) -> Finding:
    return Finding(DIAGNOSTICS_PATH, Code.DIAGNOSTICS_TABLE_INVALID, message, pointer=pointer)


def _titles(codes: JsonValue, problems: list[Finding]) -> dict[str, str]:
    titles: dict[str, str] = {}
    if not isinstance(codes, dict):
        problems.append(_table_problem("/codes", "must be an object of code to {title}"))
        return titles
    for code, entry in codes.items():
        title = entry.get("title") if isinstance(entry, dict) else None
        if not _CODE.match(code):
            problems.append(_table_problem(pointer_of(["codes", code]), "malformed code"))
        elif not isinstance(title, str) or not title.strip():
            problems.append(_table_problem(pointer_of(["codes", code]), "needs a title"))
        else:
            titles[code] = title
    return titles


def parse_table(data: JsonValue) -> DiagnosticTable:
    """Build the table from its JSON form; raise ``TableError`` listing every problem."""
    if not isinstance(data, dict):
        raise TableError([_table_problem("", "must be an object")])
    problems: list[Finding] = []
    titles = _titles(data.get("codes"), problems)
    keywords: dict[str, str] = {}
    raw_keywords = data.get("keywords")
    if not isinstance(raw_keywords, dict) or not raw_keywords:
        problems.append(_table_problem("/keywords", "must be a non-empty object"))
        raw_keywords = {}
    for keyword, code in raw_keywords.items():
        if isinstance(code, str) and code in titles:
            keywords[keyword] = code
        else:
            where = pointer_of(["keywords", keyword])
            problems.append(_table_problem(where, "must name a code defined under /codes"))
    fallback = data.get("fallback")
    if not isinstance(fallback, str) or fallback not in titles:
        problems.append(_table_problem("/fallback", "must name a code defined under /codes"))
        fallback = ""
    if problems:
        raise TableError(problems)
    return DiagnosticTable(keywords=keywords, fallback=fallback, titles=titles)


def load_table(root: Path) -> DiagnosticTable:
    """Load the diagnostics table of the repository at ``root``."""
    path = root / DIAGNOSTICS_PATH
    if not path.is_file():
        raise TableError([_table_problem("", "the diagnostics table is missing")])
    try:
        return parse_table(load_document(path))
    except DocumentError as error:
        raise TableError([error.finding(DIAGNOSTICS_PATH)]) from error


def _keyword(error: ValidationError) -> str | None:
    """Return the keyword a leaf error is attributed to.

    A failure of the schema under ``propertyNames`` is attributed to ``propertyNames``:
    the offending value is a property name, which has no instance location of its own.
    """
    trail = list(error.absolute_schema_path)
    for index, step in enumerate(trail[:-1]):
        if step == "propertyNames" and (index == 0 or trail[index - 1] not in _NAME_MAPS):
            return "propertyNames"
    keyword = error.validator
    return keyword if isinstance(keyword, str) else None


@dataclass(frozen=True)
class SchemaContext:
    """The schema an instance was validated against, with the resolver of its references."""

    schema: JsonValue
    resolver: SchemaResolver


def _enter(schema: JsonValue, resolver: SchemaResolver) -> SchemaResolver:
    """Return the resolver for references written in ``schema``: an ``$id`` moves the base."""
    if isinstance(schema, dict) and isinstance(schema.get("$id"), str):
        return resolver.in_subresource(DRAFT202012.create_resource(schema))
    return resolver


def _follow(schema: dict[str, JsonValue], resolver: SchemaResolver) -> SchemaContext | None:
    """Return the target of the ``$ref`` of ``schema``, or ``None`` if there is none."""
    reference = schema.get("$ref")
    if not isinstance(reference, str):
        return None
    try:
        resolved = resolver.lookup(reference)
    except Unresolvable:
        return None
    # The registry holds the schemas as loaded: its contents are JSON data.
    return SchemaContext(cast("JsonValue", resolved.contents), resolved.resolver)


def _locate(
    schema: JsonValue,
    resolver: SchemaResolver,
    path: Sequence[str | int],
    target: object,
    hops: int = 0,
) -> SchemaContext | None:
    """Find ``target`` in ``schema`` by the schema path the validator reports for it.

    The path does not record where the validator followed a ``$ref``, so wherever a step
    is not a member of the schema at hand, or leads nowhere, the search goes on in the
    schema it refers to. ``target`` is the value the path must end at.
    """
    resolver = _enter(schema, resolver)
    if not path:
        return SchemaContext(schema, resolver) if schema is target else None
    step = path[0]
    if isinstance(schema, list) and isinstance(step, int) and 0 <= step < len(schema):
        return _locate(schema[step], resolver, path[1:], target)
    if not isinstance(schema, dict):
        return None
    found = _locate(schema[step], resolver, path[1:], target) if step in schema else None
    if found is None and hops < _INCLUSION_DEPTH:
        referred = _follow(schema, resolver)
        if referred is not None:
            return _locate(referred.schema, referred.resolver, path, target, hops + 1)
    return found


type _Part = tuple[dict[str, JsonValue], SchemaResolver]


def _included(schema: JsonValue, resolver: SchemaResolver, depth: int = 0) -> Iterator[_Part]:
    """Yield ``schema`` and every schema it applies unconditionally: ``$ref`` and ``allOf``.

    Only object schemas are yielded, each with the resolver of its references.
    """
    if not isinstance(schema, dict) or depth > _INCLUSION_DEPTH:
        return
    resolver = _enter(schema, resolver)
    yield schema, resolver
    target = _follow(schema, resolver)
    if target is not None:
        yield from _included(target.schema, target.resolver, depth + 1)
    members = schema.get("allOf")
    if isinstance(members, list):
        for member in members:
            yield from _included(member, resolver, depth + 1)


def _narrowed(earlier: list[JsonValue] | None, allowed: list[JsonValue]) -> list[JsonValue]:
    """Return the values of ``earlier`` that ``allowed`` allows too; ``None`` is no limit."""
    if earlier is None:
        return allowed
    return [value for value in earlier if any(json_equal(value, other) for other in allowed)]


def _fixed_values(schema: JsonValue, resolver: SchemaResolver) -> list[JsonValue] | None:
    """Return the values ``const`` and ``enum`` leave to a property, or ``None`` if any."""
    values: list[JsonValue] | None = None
    for part, _ in _included(schema, resolver):
        if "const" in part:
            values = _narrowed(values, [part["const"]])
        listed = part.get("enum")
        if isinstance(listed, list):
            values = _narrowed(values, listed)
    return values


def _fixed_properties(branch: SchemaContext) -> dict[str, list[JsonValue]]:
    """Return the properties a branch requires and fixes, each with the values it allows."""
    required: set[str] = set()
    fixed: dict[str, list[JsonValue]] = {}
    for part, resolver in _included(branch.schema, branch.resolver):
        names = part.get("required")
        if isinstance(names, list):
            required.update(name for name in names if isinstance(name, str))
        properties = part.get("properties")
        if not isinstance(properties, dict):
            continue
        for name, schema in properties.items():
            values = _fixed_values(schema, resolver)
            if values is not None:
                fixed[name] = _narrowed(fixed.get(name), values)
    return {name: values for name, values in fixed.items() if name in required}


def _discriminators(branches: list[dict[str, list[JsonValue]]]) -> list[str]:
    """Return the properties that tell the branches apart.

    Such a property is required and fixed by every branch, and no value of it is allowed
    by two branches.
    """
    common = set(branches[0]).intersection(*branches[1:]) if branches else set[str]()
    return sorted(
        name
        for name in common
        if not any(
            json_equal(value, other)
            for index, branch in enumerate(branches)
            for later in branches[index + 1 :]
            for value in branch[name]
            for other in later[name]
        )
    )


def _union_branches(
    error: ValidationError, context: SchemaContext
) -> list[dict[str, list[JsonValue]]] | None:
    """Return the fixed properties of each branch of a failed union, or ``None``."""
    path = list(error.absolute_schema_path)
    union = _locate(context.schema, context.resolver, path, error.validator_value)
    if union is None or not isinstance(union.schema, list):
        return None
    return [_fixed_properties(SchemaContext(branch, union.resolver)) for branch in union.schema]


def _excluded_by_discriminator(error: ValidationError, context: SchemaContext) -> set[int]:
    """Return the branches of a failed union that a discriminator of the instance excludes."""
    instance = cast("JsonValue", error.instance)
    branches = _union_branches(error, context)
    if branches is None or not isinstance(instance, dict):
        return set()
    excluded: set[int] = set()
    for name in _discriminators(branches):
        if name in instance:
            excluded.update(
                index
                for index, branch in enumerate(branches)
                if not any(json_equal(instance[name], value) for value in branch[name])
            )
    return excluded


def _written(value: JsonValue) -> str:
    """A value of a discriminator as `expected` writes it: a string as it is, else as JSON."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _unmatched_union(
    error: ValidationError,
    context: SchemaContext,
    ruled_out_by_type: set[str | int],
    table: DiagnosticTable,
) -> Diagnostic | None:
    """The diagnostic of an `anyOf` whose discriminator matches no branch, or ``None``.

    The discriminator is that of the branches that admit an object (those not ruled out by
    a `type` failure of the value), the first in code point order if there are several.
    `expected` names it and its allowed values in code point order; a member of the value
    that holds one of those values under another name is said not to be the discriminator.
    """
    instance = cast("JsonValue", error.instance)
    if error.validator != "anyOf" or not isinstance(instance, dict):
        return None
    branches = _union_branches(error, context)
    if branches is None:
        return None
    admitting = [b for i, b in enumerate(branches) if i not in ruled_out_by_type]
    names = _discriminators(admitting) if len(admitting) > 1 else []
    if not names:
        return None
    name = names[0]
    allowed = sorted({_written(value) for branch in admitting for value in branch[name]})
    expected = f"{name}: one of {', '.join(allowed)}"
    if name in instance:
        shown = _written(instance[name])
        message = f"{name!r} is {shown!r}, but must be one of {', '.join(allowed)}"
    else:
        message = f"the discriminator {name!r} is missing; it must be one of {', '.join(allowed)}"
    fix: dict[str, JsonValue] | None = None
    aliases = sorted(
        member
        for member, value in instance.items()
        if member != name
        and not isinstance(value, dict | list)
        and any(json_equal(value, v) for branch in admitting for v in branch[name])
    )
    pointer = pointer_of(error.absolute_path)
    if aliases:
        alias = aliases[0]
        message += f"; {alias!r} is not the discriminator, {name!r} is"
        fix = {"description": f"Write {alias!r} as {name!r}: the union is told apart by {name!r}."}
        if name not in instance:
            renamed: dict[str, JsonValue] = {
                (name if member == alias else member): value for member, value in instance.items()
            }
            fix["replacement"] = {"pointer": pointer, "value": renamed}
    return Diagnostic(pointer, table.code_for("anyOf"), message, expected, fix)


def _undeclared_members(error: ValidationError) -> list[str]:
    """The members of the object that neither `properties` nor `patternProperties` admits."""
    instance, schema = error.instance, error.schema
    if not isinstance(instance, dict) or not isinstance(schema, dict):
        return []
    declared = schema.get("properties", {})
    patterns = schema.get("patternProperties", {})
    if not isinstance(declared, dict) or not isinstance(patterns, dict):
        return []
    return sorted(
        name
        for name in cast("dict[str, object]", instance)
        if name not in declared
        and not any(re.search(p, name) for p in cast("dict[str, object]", patterns))
    )


def _reduce(
    error: ValidationError, table: DiagnosticTable, context: SchemaContext
) -> set[Diagnostic]:
    if error.validator in _BRANCHING and error.context:
        branches: dict[str | int, list[ValidationError]] = {}
        for child in error.context:
            # The first step of a child's schema path is the index of its branch.
            branch = child.relative_schema_path[0] if child.relative_schema_path else -1
            branches.setdefault(branch, []).append(child)
        excluded = _excluded_by_discriminator(error, context)
        # A `type` failure of the value itself: the branch is for another kind of value.
        typed_out = {
            branch
            for branch, failures in branches.items()
            if any(f.validator == "type" and not f.relative_path for f in failures)
        }
        candidates = [
            failures
            for branch, failures in branches.items()
            if branch not in excluded and branch not in typed_out
        ]
        if len(candidates) == 1:
            reduced: set[Diagnostic] = set()
            for failure in candidates[0]:
                reduced |= _reduce(failure, table, context)
            return reduced
        unmatched = _unmatched_union(error, context, typed_out, table)
        if unmatched is not None:
            return {unmatched}
    pointer = pointer_of(error.absolute_path)
    keyword = _keyword(error)
    if keyword == "additionalProperties" and error.validator_value is False:
        members = _undeclared_members(error)
        if members:
            # Each member that no keyword admits is reported where it is, not at its object.
            code = table.code_for(keyword)
            return {
                Diagnostic(
                    pointer_of([*error.absolute_path, name]),
                    code,
                    f"{name!r} is not a member this object may have",
                )
                for name in members
            }
    # The attribution to `propertyNames` comes first: under it a `false` schema forbids a
    # name, which is a violation of `propertyNames` like any other.
    if keyword != "propertyNames" and error.validator == "not" and error.validator_value == {}:
        # `not: {}` is how a `false` schema reaches the validator: nothing is allowed here.
        return {Diagnostic(pointer, table.code_for(None), "no value is allowed here")}
    return {Diagnostic(pointer, table.code_for(keyword), error.message)}


def reduce_errors(
    errors: Iterable[ValidationError], table: DiagnosticTable, context: SchemaContext
) -> list[Diagnostic]:
    """Reduce validation errors to a sorted list of distinct (pointer, code) diagnostics.

    ``context`` is the schema the errors come from; unions are inspected in it.
    """
    diagnostics: dict[tuple[str, str], Diagnostic] = {}
    for error in errors:
        for diagnostic in sorted(
            _reduce(error, table, context), key=lambda d: (d.pointer, d.code, d.message)
        ):
            diagnostics.setdefault((diagnostic.pointer, diagnostic.code), diagnostic)
    return sorted(diagnostics.values())
