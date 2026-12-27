"""Schema files: discovery, the rules each must satisfy, and offline validation."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from functools import reduce
from pathlib import Path
from typing import TypeGuard, cast
from urllib.parse import unquote, urldefrag, urljoin

from jsonschema import Draft202012Validator, TypeChecker, validators
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012, Schema, SchemaRegistry

from pgspec.config import (
    JSON_SCHEMA_DIALECT,
    PROFILE_META_SCHEMA_PATH,
    PROFILE_ROOTS,
    SCHEMA_ROOTS,
    SCHEMA_SUFFIX,
    SPEC_BASE_URI,
)
from pgspec.diagnostics import Diagnostic, DiagnosticTable, SchemaContext, reduce_errors
from pgspec.documents import DocumentError, JsonValue, load_document, pointer_of
from pgspec.findings import Code, Finding
from pgspec.patterns import PatternError, to_python
from pgspec.profile import Documents, Violation, escape, lint

# Formats the validator asserts without optional dependencies. Any other ``format`` value
# would be silently ignored, so a schema using one is reported instead. The set is written
# out, as docs/conventions.md lists it: an optional package that another dependency installs
# — `rfc3339-validator`, for `date-time` and `time` — must not widen what schemas may use.
SUPPORTED_FORMATS = frozenset({"date", "email", "idn-email", "ipv4", "ipv6", "regex", "uuid"})

# Where JSON Schema 2020-12 keywords hold subschemas.
_SCHEMA_KEYWORDS = (
    "additionalProperties",
    "unevaluatedProperties",
    "items",
    "unevaluatedItems",
    "contains",
    "propertyNames",
    "not",
    "if",
    "then",
    "else",
    "contentSchema",
)
_SCHEMA_LIST_KEYWORDS = ("allOf", "anyOf", "oneOf", "prefixItems")
_SCHEMA_MAP_KEYWORDS = ("properties", "patternProperties", "$defs", "dependentSchemas")
# Keywords the validator reports itself, at the containing object or array, when `false`.
_CLOSING_KEYWORDS = ("additionalProperties", "unevaluatedProperties", "items", "unevaluatedItems")

# References that depend on the path of evaluation; the checker resolves static ones only.
_DYNAMIC_KEYWORDS = ("$dynamicRef", "$dynamicAnchor")

# What a `false` subschema is replaced with before validation; see `_normalise`.
FALSE_SCHEMA: dict[str, JsonValue] = {"not": {}}


# --------------------------------------------------------------------------- numbers
#
# Documents hold numbers as `int` and `Decimal` (see `pgspec.documents`). The stock
# validator knows neither that a `Decimal` can be an integer nor how to divide one
# exactly, so the two type checks and `multipleOf` are replaced. Equality (`const`,
# `enum`, `uniqueItems`) and the bounds compare `int` and `Decimal` exactly as they are.


def _is_number(_checker: TypeChecker, instance: object) -> bool:
    return _is_real(instance)


def _parts(number: float | Decimal) -> tuple[int, int, int] | None:
    """Return ``number`` as (coefficient, its number of digits, exponent of ten).

    ``None`` stands for a number that is not finite.
    """
    _, digits, exponent = Decimal(number).as_tuple()
    if not isinstance(exponent, int):
        return None
    coefficient = reduce(lambda value, digit: value * 10 + digit, digits, 0)
    return coefficient, len(digits), exponent


def _is_integer(_checker: TypeChecker, instance: object) -> bool:
    """Tell whether ``instance`` is a number without a fractional part: ``1.0`` is one."""
    if not _is_real(instance):
        return False
    parts = _parts(instance)
    if parts is None:
        return False
    coefficient, length, exponent = parts
    if exponent >= 0:
        return True
    scale: int = 10 ** min(-exponent, length)
    return coefficient % scale == 0


def is_multiple(number: float | Decimal, step: float | Decimal) -> bool:
    """Tell exactly whether ``number`` is an integer multiple of ``step``."""
    number_parts, step_parts = _parts(number), _parts(step)
    if number_parts is None or step_parts is None:
        return False
    (coefficient, length, exponent), (divisor, _, divisor_exponent) = number_parts, step_parts
    if coefficient == 0 or divisor == 0:
        return coefficient == 0
    shift = exponent - divisor_exponent
    if shift >= 0:
        # coefficient * 10**shift without writing the power out: it can have any size.
        power: int = pow(10, shift, divisor)
        return coefficient * power % divisor == 0
    if -shift > length:
        return False
    scale: int = 10**-shift
    return coefficient % (divisor * scale) == 0


def _is_real(value: object) -> TypeGuard[int | float | Decimal]:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def _multiple_of(
    _validator: Validator, step: object, instance: object, _schema: object
) -> Iterator[ValidationError]:
    if _is_real(instance) and _is_real(step) and not is_multiple(instance, step):
        yield ValidationError(f"{instance!r} is not a multiple of {step!r}")


# Naming a version registers the class for the `$schema` URI of the dialect. The validator
# picks its class anew by that URI wherever a schema declares `$schema`, which every
# schema file does at its root, so without the registration a reference from one file to
# another would fall back to the stock class and to inexact numbers.
# The published stubs leave `extend` untyped; the cast states what it returns: a
# validator class like the one it extends.
ExactValidator = cast(
    "type[Validator]",
    validators.extend(  # type: ignore[no-untyped-call]  # pyright: ignore[reportUnknownMemberType] - see above
        Draft202012Validator,
        validators={"multipleOf": _multiple_of},
        type_checker=Draft202012Validator.TYPE_CHECKER.redefine_many(
            {"integer": _is_integer, "number": _is_number}
        ),
        version="2020-12 with exact numbers",
    ),
)


def schema_id(path: str) -> str:
    """Return the identifier the schema file at repository-relative ``path`` must declare."""
    return SPEC_BASE_URI + path


def is_schema_path(path: str) -> bool:
    """Tell whether ``path`` names a schema file in one of the schema directories."""
    return path.endswith(SCHEMA_SUFFIX) and path.split("/", 1)[0] in SCHEMA_ROOTS


def _children(schema: dict[str, JsonValue]) -> Iterator[tuple[tuple[str | int, ...], JsonValue]]:
    """Yield the direct subschemas of ``schema`` with their location relative to it."""
    for keyword, value in schema.items():
        if keyword in _SCHEMA_KEYWORDS:
            yield (keyword,), value
        elif keyword in _SCHEMA_LIST_KEYWORDS and isinstance(value, list):
            for index, item in enumerate(value):
                yield (keyword, index), item
        elif keyword in _SCHEMA_MAP_KEYWORDS and isinstance(value, dict):
            for name, item in value.items():
                yield (keyword, name), item


def profile_pattern(expression: str) -> str:
    """Return the pattern the validator searches with, to give ``expression`` its meaning.

    A pattern of the portable subset is translated so that Python's `re` matches it as the
    type profile defines. Any other expression keeps the meaning `re` gives it: it can
    only stand in a schema the profile does not bind, or one with a finding already.
    """
    try:
        return to_python(expression)
    except PatternError:
        return expression


type Translation = Callable[[str], str]


def _translate_patterns(schema: dict[str, JsonValue], translate: Translation) -> None:
    """Give the ``pattern`` and the ``patternProperties`` keys of one schema their meaning."""
    pattern = schema.get("pattern")
    if isinstance(pattern, str):
        schema["pattern"] = translate(pattern)
    named = schema.get("patternProperties")
    if isinstance(named, dict):
        schema["patternProperties"] = {translate(key): value for key, value in named.items()}


def _normalise(
    schema: dict[str, JsonValue], translate: Translation = profile_pattern
) -> dict[str, JsonValue]:
    """Return ``schema`` prepared for the validator.

    `false` subschemas are spelled as the equivalent ``{"not": {}}``: the validator reports
    a violated `false` subschema at the location of the parent value; spelled as ``not``
    it is reported at the value the subschema applies to. The closing keywords keep
    `false`: there the validator already reports the containing object or array, which is
    the location wanted.

    Regular expressions are translated by ``translate``, by default `profile_pattern`, so
    that ``pattern`` and ``patternProperties`` mean what the type profile says, not what `re`
    says.
    """
    result = dict(schema)
    for location, child in _children(schema):
        keyword = str(location[0])
        replacement: JsonValue
        if isinstance(child, dict):
            replacement = _normalise(child, translate)
        elif child is False and keyword not in _CLOSING_KEYWORDS:
            replacement = dict(FALSE_SCHEMA)
        else:
            continue
        if len(location) == 1:
            result[keyword] = replacement
            continue
        container = result[keyword]
        if isinstance(container, list):
            container = list(container)
            container[int(location[1])] = replacement
        elif isinstance(container, dict):
            container = {**container, str(location[1]): replacement}
        result[keyword] = container
    _translate_patterns(result, translate)
    return result


def validation_errors(validator: Validator, instance: JsonValue) -> list[ValidationError]:
    """Every error of validating ``instance``, with the precise type `_errors` gives them."""
    return _errors(validator, instance)


def _errors(validator: Validator, instance: JsonValue) -> list[ValidationError]:
    # The published stubs leave one overload of `iter_errors` partly untyped, type its
    # items loosely and do not count `Decimal` among the values a document can hold; this
    # function is the one place that gives the call and its result a precise type.
    errors: list[ValidationError] = list(
        validator.iter_errors(  # pyright: ignore[reportUnknownMemberType] - see above
            instance  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType] - see above
        )
    )
    return errors


@dataclass(frozen=True)
class SchemaSet:
    """Schemas keyed by repository path, resolvable among themselves by ``$id``."""

    schemas: dict[str, dict[str, JsonValue]]
    registry: SchemaRegistry

    @classmethod
    def of(cls, schemas: dict[str, dict[str, JsonValue]]) -> "SchemaSet":
        """Build the set from parsed schema files, registering each under its identifier."""
        prepared = {path: _normalise(schema) for path, schema in schemas.items()}
        resources: list[tuple[str, Resource[Schema]]] = [
            (schema_id(path), Resource.from_contents(schema, default_specification=DRAFT202012))
            for path, schema in prepared.items()
        ]
        # Crawling makes embedded resources and anchors known once, for every lookup.
        return cls(prepared, Registry[Schema]().with_resources(resources).crawl())

    def without(self, paths: set[str]) -> "SchemaSet":
        """Return the set with ``paths`` no longer selectable for validation."""
        kept = {path: schema for path, schema in self.schemas.items() if path not in paths}
        return SchemaSet(kept, self.registry)

    def diagnose(self, path: str, instance: JsonValue, table: DiagnosticTable) -> list[Diagnostic]:
        """Validate ``instance`` against the schema at ``path`` and reduce the outcome."""
        validator = ExactValidator(
            self.schemas[path],
            registry=self.registry,
            format_checker=ExactValidator.FORMAT_CHECKER,
        )
        # The same resolver the validator starts with: the base is the `$id` of the schema.
        resource = DRAFT202012.create_resource(self.schemas[path])
        context = SchemaContext(self.schemas[path], self.registry.resolver_with_root(resource))
        try:
            return reduce_errors(_errors(validator, instance), table, context)
        except Unresolvable as error:
            return [Diagnostic("", table.code_for("$ref"), f"unresolvable reference: {error}")]
        except RecursionError:
            message = "the references of the schema never end, or the document is nested too deep"
            return [Diagnostic("", table.code_for("$ref"), message)]


@dataclass(frozen=True)
class _Place:
    """An object schema inside a schema file: where it is and what its references are against."""

    pointer: tuple[str | int, ...]
    schema: dict[str, JsonValue]
    base: str


def _join(base: str, reference: str) -> str | None:
    """Return ``reference`` resolved against ``base``, or ``None`` if it is not a URI reference."""
    try:
        return urljoin(base, reference)
    except ValueError:
        return None


def _places(node: JsonValue, pointer: tuple[str | int, ...], base: str) -> Iterator[_Place]:
    """Yield every object schema in ``node``, each with the base URI in force inside it.

    An ``$id`` below the root starts an embedded resource: references inside it resolve
    against that identifier, not against the identifier of the file.
    """
    if not isinstance(node, dict):
        return
    identifier = node.get("$id")
    if pointer and isinstance(identifier, str):
        base = urldefrag(_join(base, identifier) or base).url
    yield _Place(pointer, node, base)
    for location, child in _children(node):
        yield from _places(child, (*pointer, *location), base)


def _leads_to_schema(schema: JsonValue, tokens: list[str]) -> bool:
    if not tokens or not isinstance(schema, dict):
        return not tokens and isinstance(schema, dict | bool)
    keyword, rest = tokens[0], tokens[1:]
    holder = schema.get(keyword)
    if keyword in _SCHEMA_KEYWORDS and keyword in schema:
        return _leads_to_schema(holder, rest)
    name = rest[0] if rest else ""
    if keyword in _SCHEMA_LIST_KEYWORDS and isinstance(holder, list) and name.isdecimal():
        return int(name) < len(holder) and _leads_to_schema(holder[int(name)], rest[1:])
    if keyword in _SCHEMA_MAP_KEYWORDS and isinstance(holder, dict) and name in holder:
        return _leads_to_schema(holder[name], rest[1:])
    return False


def _malformed_identifiers(path: str, schema: dict[str, JsonValue]) -> list[Finding]:
    """Return a finding for every ``$id`` in the file that is not a URI reference."""
    return [
        Finding(
            path,
            Code.SCHEMA_ID,
            f"`$id` {identifier!r} is not a URI reference",
            pointer=pointer_of((*place.pointer, "$id")),
        )
        for place in _places(schema, (), schema_id(path))
        if isinstance(identifier := place.schema.get("$id"), str)
        and _join(place.base, identifier) is None
    ]


def _is_schema_location(resource: JsonValue, fragment: str) -> bool:
    """Tell whether the JSON pointer ``fragment`` leads to a schema inside ``resource``.

    Every step must go through a keyword that holds schemas, so the target is a value the
    validator would apply as a schema, not data that merely looks like one.
    """
    tokens = unquote(fragment[1:]).split("/")
    return _leads_to_schema(
        resource, [token.replace("~1", "/").replace("~0", "~") for token in tokens]
    )


type _Resources = dict[str, tuple[str, tuple[str | int, ...], JsonValue]]


def _collect_resources(
    schemas: dict[str, dict[str, JsonValue]],
) -> tuple[_Resources, list[Finding]]:
    """Map the identifier of every schema resource to its file, its place and its content.

    The files come first, under the identifier their path gives them; then the embedded
    resources. An embedded identifier that is already taken is a finding.
    """
    resources: _Resources = {
        schema_id(path): (path, (), schema) for path, schema in schemas.items()
    }
    findings: list[Finding] = []
    for path, schema in schemas.items():
        for place in _places(schema, (), schema_id(path)):
            if not place.pointer or not isinstance(place.schema.get("$id"), str):
                continue
            if place.base not in resources:
                resources[place.base] = (path, place.pointer, place.schema)
                continue
            owner, where, _ = resources[place.base]
            taken = owner + (f"#{pointer_of(where)}" if where else "")
            message = f"embedded `$id` {place.base} is already the identifier of {taken}"
            pointer = pointer_of((*place.pointer, "$id"))
            findings.append(Finding(path, Code.SCHEMA_ID, message, pointer=pointer))
    return resources, findings


def _reference_problem(
    reference: str, base: str, registry: SchemaRegistry, resources: _Resources
) -> str | None:
    """Return what is wrong with a ``$ref`` written where ``base`` is in force, if anything."""
    unresolved = "does not resolve to a schema in this repository"
    target = _join(base, reference)
    if target is None:
        return unresolved
    uri, fragment = urldefrag(target)
    try:
        registry.resolver().lookup(target)
    except Unresolvable:
        return unresolved
    if uri not in resources:
        return unresolved
    if fragment.startswith("/") and not _is_schema_location(resources[uri][2], fragment):
        return "resolves to a location that is not a schema"
    return None


def _regular_expressions(schema: dict[str, JsonValue]) -> Iterator[tuple[tuple[str, ...], str]]:
    """Yield the regular expressions of one schema, each with its location inside it."""
    pattern = schema.get("pattern")
    if isinstance(pattern, str):
        yield ("pattern",), pattern
    named = schema.get("patternProperties")
    if isinstance(named, dict):
        for expression in named:
            yield ("patternProperties", expression), expression


def _regex_problem(expression: str) -> str | None:
    """Return why the validator cannot use ``expression``, or ``None`` if it can.

    The validator matches with the `re` module of Python, so that is the syntax checked.
    """
    try:
        re.compile(expression)
    except re.error as error:
        return str(error)
    except (RecursionError, OverflowError) as error:
        return f"{type(error).__name__}: {error}"
    return None


def _referred_files(
    path: str, schema: dict[str, JsonValue], resources: _Resources
) -> Iterator[tuple[str, str, str]]:
    """Yield (pointer, reference, file) for every ``$ref`` that leads into a schema file."""
    for place in _places(schema, (), schema_id(path)):
        reference = place.schema.get("$ref")
        target = _join(place.base, reference) if isinstance(reference, str) else None
        if isinstance(reference, str) and target is not None:
            resource = resources.get(urldefrag(target).url)
            if resource is not None:
                yield pointer_of((*place.pointer, "$ref")), reference, resource[0]


def _spread_invalidity(
    schemas: dict[str, dict[str, JsonValue]], resources: _Resources, invalid: set[str]
) -> list[Finding]:
    """Add to ``invalid`` every schema that refers, however indirectly, to an invalid one.

    Validation against such a schema has no defined outcome either. Each reference that
    makes a schema unusable is a finding.
    """
    findings: list[Finding] = []
    grown = True
    while grown:
        grown = False
        for path, schema in schemas.items():
            if path in invalid:
                continue
            for pointer, reference, target in _referred_files(path, schema, resources):
                if target in invalid:
                    message = (
                        f"`$ref` {reference!r} refers to {target}, which is not a valid schema"
                    )
                    findings.append(
                        Finding(path, Code.SCHEMA_REF_UNRESOLVED, message, pointer=pointer)
                    )
                    grown = True
            if grown:
                invalid.add(path)
                break
    return findings


def _check_keywords(
    path: str, schema: dict[str, JsonValue], registry: SchemaRegistry, resources: _Resources
) -> Iterator[Finding]:
    """Check ``$ref``, the dynamic keywords and ``format`` in every schema of the file."""
    for place in _places(schema, (), schema_id(path)):
        reference = place.schema.get("$ref")
        if isinstance(reference, str):
            problem = _reference_problem(reference, place.base, registry, resources)
            if problem is not None:
                pointer = pointer_of((*place.pointer, "$ref"))
                message = f"`$ref` {reference!r} {problem}"
                yield Finding(path, Code.SCHEMA_REF_UNRESOLVED, message, pointer=pointer)
        for keyword in _DYNAMIC_KEYWORDS:
            if keyword in place.schema:
                message = f"`{keyword}` is not supported by this checker; use `$anchor` and `$ref`"
                pointer = pointer_of((*place.pointer, keyword))
                yield Finding(path, Code.SCHEMA_REF_UNRESOLVED, message, pointer=pointer)
        for location, expression in _regular_expressions(place.schema):
            problem = _regex_problem(expression)
            if problem is not None:
                message = f"not a regular expression the checker can use: {problem}"
                pointer = pointer_of((*place.pointer, *location))
                yield Finding(path, Code.SCHEMA_INVALID, message, pointer=pointer)
        name = place.schema.get("format")
        if isinstance(name, str) and name not in SUPPORTED_FORMATS:
            message = f"format {name!r} is not asserted by this checker"
            pointer = pointer_of((*place.pointer, "format"))
            yield Finding(path, Code.SCHEMA_FORMAT_UNSUPPORTED, message, pointer=pointer)


def _check_text(path: str, schema: dict[str, JsonValue], key: str, code: Code) -> list[Finding]:
    value = schema.get(key)
    if isinstance(value, str) and value.strip():
        return []
    return [Finding(path, code, f"`{key}` must be a non-empty string", pointer=f"/{key}")]


def _check_schema(
    path: str, schema: dict[str, JsonValue], registry: SchemaRegistry, resources: _Resources
) -> list[Finding]:
    findings: list[Finding] = []
    meta = ExactValidator(ExactValidator.META_SCHEMA, registry=Registry())
    errors: list[ValidationError] = sorted(
        _errors(meta, schema), key=lambda e: list(map(str, e.absolute_path))
    )
    findings.extend(
        Finding(path, Code.SCHEMA_INVALID, error.message, pointer=pointer_of(error.absolute_path))
        for error in errors
    )
    if schema.get("$schema") != JSON_SCHEMA_DIALECT:
        message = f"`$schema` must be {JSON_SCHEMA_DIALECT}"
        findings.append(Finding(path, Code.SCHEMA_DIALECT, message, pointer="/$schema"))
    if schema.get("$id") != schema_id(path):
        message = f"`$id` must be {schema_id(path)}"
        findings.append(Finding(path, Code.SCHEMA_ID, message, pointer="/$id"))
    findings.extend(_check_text(path, schema, "title", Code.SCHEMA_TITLE))
    findings.extend(_check_text(path, schema, "description", Code.SCHEMA_DESCRIPTION))
    findings.extend(_check_keywords(path, schema, registry, resources))
    return findings


# The outcomes of loading, by the paths and bytes of the schema files they were loaded from.
_LOADED: dict[tuple[tuple[str, bytes], ...], tuple[SchemaSet, list[Finding], int]] = {}
# How many outcomes are kept; the oldest is dropped first.
_LOADED_LIMIT = 8


def forget_loaded_schemas() -> None:
    """Drop every remembered outcome of loading, for a caller that changes how schemas load."""
    _LOADED.clear()


def _snapshot(root: Path, files: list[str]) -> tuple[tuple[str, bytes], ...] | None:
    """Return the paths and bytes of the schema files, or ``None`` when one cannot be read."""
    try:
        return tuple((path, (root / path).read_bytes()) for path in files if is_schema_path(path))
    except OSError:
        return None


def load_schemas(root: Path, files: list[str]) -> tuple[SchemaSet, list[Finding], int]:
    """Load and check every schema file among ``files``.

    Returns the usable schemas, the findings, and the number of schema files seen. The
    outcome depends only on the paths and the bytes of the schema files, so loading the
    same files again, here or in a copy of the tree, returns the outcome already computed;
    the set is never changed by its users.
    """
    snapshot = _snapshot(root, files)
    if snapshot is not None and snapshot in _LOADED:
        schema_set, findings, count = _LOADED[snapshot]
        return schema_set, list(findings), count
    loaded = _load_schemas(root, files)
    if snapshot is not None:
        if len(_LOADED) >= _LOADED_LIMIT:
            del _LOADED[next(iter(_LOADED))]
        _LOADED[snapshot] = loaded
    schema_set, findings, count = loaded
    return schema_set, list(findings), count


def _load_schemas(root: Path, files: list[str]) -> tuple[SchemaSet, list[Finding], int]:
    findings: list[Finding] = []
    schemas: dict[str, dict[str, JsonValue]] = {}
    paths = [path for path in files if is_schema_path(path)]
    for path in paths:
        try:
            schema = load_document(root / path)
        except DocumentError as error:
            findings.append(error.finding(path))
            continue
        if isinstance(schema, dict):
            schemas[path] = schema
        else:
            findings.append(
                Finding(path, Code.SCHEMA_INVALID, "a schema file must hold an object", pointer="")
            )
    for path in list(schemas):
        problems = _malformed_identifiers(path, schemas[path])
        if problems:
            # Nothing can be resolved against an identifier that is not a URI reference,
            # so the file takes no further part: no reference reaches it.
            findings.extend(problems)
            del schemas[path]
    schema_set = SchemaSet.of(schemas)
    resources, problems = _collect_resources(schemas)
    findings.extend(problems)
    invalid: set[str] = set()
    for path, schema in schemas.items():
        problems = _check_schema(path, schema, schema_set.registry, resources)
        findings.extend(problems)
        # Validating against a schema that is not itself valid has no defined outcome.
        if any(problem.code is Code.SCHEMA_INVALID for problem in problems):
            invalid.add(path)
    findings.extend(_spread_invalidity(schemas, resources, invalid))
    findings.extend(_check_profile(schemas, schema_set, invalid))
    return schema_set.without(invalid), findings, len(paths)


def _meta_violations(validator: Validator, schema: dict[str, JsonValue]) -> list[Violation]:
    errors = sorted(_errors(validator, schema), key=lambda e: list(map(str, e.absolute_path)))
    return [
        Violation(
            "".join(f"/{escape(str(p))}" for p in error.absolute_path),
            "meta-schema",
            (f"not valid under the profile's meta-schema: {error.message}"),
        )
        for error in errors
    ]


def _check_profile(
    schemas: dict[str, dict[str, JsonValue]], schema_set: SchemaSet, invalid: set[str]
) -> list[Finding]:
    """Check that every schema the type profile binds is a profile schema.

    The profile binds the schemas under `PROFILE_ROOTS`. Membership is decided by the
    meta-schema of the profile and by the rules of `pgspec.profile`; a repository without
    the meta-schema has no profile, and nothing is checked. A meta-schema that is not a
    valid schema has its own findings, and then only the code rules are checked.
    """
    if PROFILE_META_SCHEMA_PATH not in schemas:
        return []
    meta: Validator | None = None
    if PROFILE_META_SCHEMA_PATH not in invalid:
        meta = ExactValidator(
            schema_set.schemas[PROFILE_META_SCHEMA_PATH],
            registry=schema_set.registry,
            format_checker=ExactValidator.FORMAT_CHECKER,
        )
    documents = Documents({schema_id(path): schema for path, schema in schemas.items()})
    findings: list[Finding] = []
    for path, schema in schemas.items():
        if path.split("/", 1)[0] not in PROFILE_ROOTS:
            continue
        violations = lint(schema_id(path), schema, documents)
        if not violations and meta is not None:
            # The walk explains what the meta-schema rejects; whatever it does not explain
            # is still a violation.
            violations = _meta_violations(meta, schema)
        findings.extend(
            Finding(
                path,
                Code.SCHEMA_OUTSIDE_PROFILE,
                f"outside the type profile [{violation.rule}]: {violation.message}",
                pointer=violation.pointer,
            )
            for violation in violations
        )
    return findings


def normalise_schema(
    schema: dict[str, JsonValue], translate: Translation = profile_pattern
) -> dict[str, JsonValue]:
    """Return ``schema`` prepared for the validator as the schema files are (`_normalise`),
    its patterns translated by ``translate``."""
    return _normalise(schema, translate)
