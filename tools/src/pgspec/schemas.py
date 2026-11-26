"""Schema files: discovery, the rules each must satisfy, and offline validation."""

from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from functools import reduce
from pathlib import Path
from typing import TypeGuard, cast

from jsonschema import Draft202012Validator, TypeChecker, validators
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012, Schema, SchemaRegistry

from pgspec.config import JSON_SCHEMA_DIALECT, SCHEMA_ROOTS, SCHEMA_SUFFIX, SPEC_BASE_URI
from pgspec.diagnostics import Diagnostic, DiagnosticTable, SchemaContext, reduce_errors
from pgspec.documents import DocumentError, JsonValue, load_document, pointer_of
from pgspec.findings import Code, Finding

# Formats the validator asserts without optional dependencies. Any other ``format`` value
# would be silently ignored, so a schema using one is reported instead.
SUPPORTED_FORMATS = frozenset(Draft202012Validator.FORMAT_CHECKER.checkers)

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


def _normalise(schema: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """Return ``schema`` with `false` subschemas spelled as the equivalent ``{"not": {}}``.

    The validator reports a violated `false` subschema at the location of the parent
    value; spelled as ``not`` it is reported at the value the subschema applies to.
    The closing keywords keep `false`: there the validator already reports the
    containing object or array, which is the location wanted.
    """
    result = dict(schema)
    for location, child in _children(schema):
        keyword = str(location[0])
        replacement: JsonValue
        if isinstance(child, dict):
            replacement = _normalise(child)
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
    return result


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
        return cls(prepared, Registry[Schema]().with_resources(resources))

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


def _keywords(node: JsonValue, path: tuple[str | int, ...]) -> Iterator[tuple[str, str, str]]:
    """Yield (pointer, keyword, value) for every ``$ref`` and ``format`` in a schema."""
    if not isinstance(node, dict):
        return
    for keyword in ("$ref", "format"):
        value = node.get(keyword)
        if isinstance(value, str):
            yield pointer_of((*path, keyword)), keyword, value
    for location, child in _children(node):
        yield from _keywords(child, (*path, *location))


def _check_text(path: str, schema: dict[str, JsonValue], key: str, code: Code) -> list[Finding]:
    value = schema.get(key)
    if isinstance(value, str) and value.strip():
        return []
    return [Finding(path, code, f"`{key}` must be a non-empty string", pointer=f"/{key}")]


def _check_schema(
    path: str, schema: dict[str, JsonValue], registry: SchemaRegistry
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
    resolver = registry.resolver(base_uri=schema_id(path))
    for pointer, keyword, value in _keywords(schema, ()):
        if keyword == "format":
            if value not in SUPPORTED_FORMATS:
                message = f"format {value!r} is not asserted by this checker"
                findings.append(
                    Finding(path, Code.SCHEMA_FORMAT_UNSUPPORTED, message, pointer=pointer)
                )
            continue
        try:
            resolver.lookup(value)
        except Unresolvable:
            message = f"`$ref` {value!r} does not resolve to a schema in this repository"
            findings.append(Finding(path, Code.SCHEMA_REF_UNRESOLVED, message, pointer=pointer))
    return findings


def load_schemas(root: Path, files: list[str]) -> tuple[SchemaSet, list[Finding], int]:
    """Load and check every schema file among ``files``.

    Returns the usable schemas, the findings, and the number of schema files seen.
    """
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
    schema_set = SchemaSet.of(schemas)
    invalid: set[str] = set()
    for path, schema in schemas.items():
        problems = _check_schema(path, schema, schema_set.registry)
        findings.extend(problems)
        # Validating against a schema that is not itself valid has no defined outcome.
        if any(problem.code is Code.SCHEMA_INVALID for problem in problems):
            invalid.add(path)
    return schema_set.without(invalid), findings, len(paths)
