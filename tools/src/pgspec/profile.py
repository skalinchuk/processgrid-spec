"""Membership of the type profile: is a schema file of this repository a profile schema?

The type profile (`profiles/json-schema-profile.md`) is decided by two parts together: the
meta-schema `profiles/json-schema-profile.schema.json`, and the rules a JSON Schema cannot
express, which this module checks by code. Every violation is a finding `PGM008` at the
offending location, with the identifier of the rule it breaks.

Besides the code rules, a walk over the schema explains keyword by keyword why the
meta-schema rejects it, because the meta-schema's own verdict says only that no kind of
schema matched. The meta-schema stays binding: when the walk finds nothing and the
meta-schema still rejects the schema, its failures are reported as they are.
"""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TypeGuard, cast
from urllib.parse import urldefrag, urljoin

from pgspec.documents import JsonValue, json_equal
from pgspec.patterns import problem as pattern_problem

type Schema = dict[str, JsonValue]

DIALECT = "https://json-schema.org/draft/2020-12/schema"
DEF_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
# The forms of `$ref` the profile allows, as the meta-schema states them.
REFERENCE_FORM = (
    r"^(?:#/\$defs/[A-Za-z][A-Za-z0-9_.-]*"
    r"|(?:\.\./|\./)*[a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)*\.schema\.json"
    r"(?:#/\$defs/[A-Za-z][A-Za-z0-9_.-]*)?)$"
)
_REFERENCE = re.compile(REFERENCE_FORM)

ANNOTATIONS = frozenset(
    {"title", "description", "default", "examples", "deprecated", "readOnly", "writeOnly"}
    | {"$comment"}
)
ROOT_ONLY = frozenset({"$schema", "$id", "$defs"})
FORMATS = frozenset(
    {"date", "time", "date-time", "duration", "email", "uri", "uuid", "ipv4", "ipv6", "hostname"}
)
TYPES = frozenset({"null", "boolean", "string", "number", "integer", "array", "object"})
EVERY_TYPE = TYPES
KEYWORDS_BY_TYPE: dict[str, frozenset[str]] = {
    "null": frozenset({"const", "enum"}),
    "boolean": frozenset({"const", "enum"}),
    "string": frozenset(
        {"minLength", "maxLength", "pattern", "format", "contentEncoding", "contentMediaType"}
        | {"const", "enum"}
    ),
    "number": frozenset(
        {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"}
        | {"const", "enum"}
    ),
    "array": frozenset({"items", "prefixItems", "minItems", "maxItems", "uniqueItems"}),
    "object": frozenset({"properties", "required", "additionalProperties", "propertyNames"}),
}
KEYWORDS_BY_TYPE["integer"] = KEYWORDS_BY_TYPE["number"]
PROFILE_KEYWORDS: frozenset[str] = (
    ANNOTATIONS
    | ROOT_ONLY
    | {"type", "$ref", "anyOf", "oneOf", "const", "enum"}
    | frozenset[str]().union(*KEYWORDS_BY_TYPE.values())
)
_ASSERTIONS = PROFILE_KEYWORDS - ANNOTATIONS - ROOT_ONLY - {"const", "enum"}
_KEY_KEYWORDS = frozenset({"type", "minLength", "maxLength", "pattern"}) | ANNOTATIONS

# Keywords of JSON Schema 2020-12, and of neighbours of it, that the profile leaves out.
FORBIDDEN_KEYWORDS: dict[str, str] = {
    "not": "negation is not in the profile",
    "if": "conditionals (if/then/else) are not in the profile",
    "then": "conditionals (if/then/else) are not in the profile",
    "else": "conditionals (if/then/else) are not in the profile",
    "allOf": "intersections (allOf) are not in the profile",
    "patternProperties": "patternProperties is not in the profile; a map uses propertyNames",
    "additionalItems": "additionalItems is the draft 7 tuple form; use prefixItems and items",
    "contains": "contains is not in the profile",
    "minContains": "contains is not in the profile",
    "maxContains": "contains is not in the profile",
    "dependentRequired": "conditional presence (dependentRequired) is not in the profile",
    "dependentSchemas": "conditional schemas (dependentSchemas) are not in the profile",
    "dependencies": "dependencies is a draft 7 keyword and is not in the profile",
    "unevaluatedProperties": "unevaluatedProperties is not in the profile",
    "unevaluatedItems": "unevaluatedItems is not in the profile",
    "minProperties": "minProperties is not in the profile",
    "maxProperties": "maxProperties is not in the profile",
    "$dynamicRef": "dynamic references are not in the profile",
    "$dynamicAnchor": "dynamic references are not in the profile",
    "$anchor": "anchors are not in the profile; refer to $defs by pointer",
    "$recursiveRef": "draft 2019-09 recursion is not in the profile",
    "$recursiveAnchor": "draft 2019-09 recursion is not in the profile",
    "$vocabulary": "vocabularies are declared by meta-schemas, not by profile schemas",
    "definitions": "definitions is the draft 7 name; use $defs",
    "discriminator": "discriminator is an OpenAPI keyword, not JSON Schema",
    "contentSchema": "contentSchema is not in the profile",
}

# The rules, by the identifier a finding names. The first group is what the meta-schema
# expresses, the second what only code can check.
RULES = {
    "keyword": "Only the keywords of the profile are allowed.",
    "root-keyword": "$schema, $id and $defs appear only at the root.",
    "dialect": "$schema, when present, names JSON Schema 2020-12.",
    "type": "type is one JSON type, or one JSON type together with null.",
    "keyword-type": "An assertion keyword applies to the type the schema declares.",
    "untyped-assertion": "An assertion keyword other than const and enum needs a type.",
    "format": "format takes one of the recognised values.",
    "ref-form": "$ref is #/$defs/<name> or a relative path to a schema file of the repository.",
    "ref-sibling": "Only annotations stand beside $ref.",
    "union-form": "anyOf and oneOf list two or more schemas; a schema is one union at most.",
    "literal": "const and enum values are scalars; enum is a non-empty list of distinct values.",
    "object-closure": "An object schema states additionalProperties.",
    "map-form": "A map (additionalProperties: <schema>) has no properties or required.",
    "items-form": "items is one schema or false; prefixItems is a non-empty list.",
    "value": "Keyword values have the types JSON Schema gives them.",
    "def-name": "A definition name starts with a letter and has letters, digits, _ . - only.",
    "meta-schema": "The schema is valid under the profile's meta-schema.",
    "pattern": "A pattern is in the portable regular-expression subset.",
    "union": "A union is discriminated or its branches have pairwise disjoint types.",
    "ref-resolves": "A $ref resolves to a schema.",
    "recursion": "Every cycle of references passes through properties, items or a map.",
    "required-declared": "Every required property is declared in properties.",
    "literal-type": "const and enum values have the declared type.",
    "literal-overlap": "const beside enum is one of the enum values, so the schema admits one.",
    "items-false": "items: false appears only after prefixItems.",
    "bounds": "The bounds of a schema admit at least one value.",
}

_SCHEMA_MAPS = ("properties", "$defs", "patternProperties", "dependentSchemas")
_SCHEMA_LISTS = ("anyOf", "oneOf", "allOf", "prefixItems")
_SCHEMA_SINGLE = (
    "not", "if", "then", "else", "contains", "propertyNames", "additionalProperties",
    "unevaluatedProperties", "unevaluatedItems", "additionalItems", "contentSchema",
)  # fmt: skip
# How long a chain of references is followed before it counts as unending.
_MAX_DEPTH = 32


@dataclass(frozen=True, order=True)
class Violation:
    """One way in which a schema is outside the profile."""

    pointer: str
    rule: str
    message: str


# --------------------------------------------------------------------------- values


def is_number(value: object) -> TypeGuard[int | float | Decimal]:
    """Tell whether ``value`` is a JSON number (a boolean is not)."""
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def is_integer_value(value: object) -> bool:
    """Tell whether ``value`` is a number without a fractional part, however written."""
    if not is_number(value):
        return False
    exact = Decimal(value)
    return exact.is_finite() and exact == exact.to_integral_value()


def _count(value: object) -> TypeGuard[int | float | Decimal]:
    return is_integer_value(value) and cast("int | Decimal", value) >= 0


def value_types(value: object) -> frozenset[str]:
    """Return the profile types a JSON value belongs to."""
    if value is None:
        return frozenset({"null"})
    if isinstance(value, bool):
        return frozenset({"boolean"})
    if isinstance(value, str):
        return frozenset({"string"})
    if is_number(value):
        return frozenset({"number", "integer"} if is_integer_value(value) else {"number"})
    if isinstance(value, list):
        return frozenset({"array"})
    return frozenset({"object"})


def _value_kinds(value: object) -> frozenset[str]:
    """Return the type set of one value: `number` stands for numbers that are not integers."""
    if is_number(value):
        return frozenset({"integer"} if is_integer_value(value) else {"number"})
    return value_types(value)


def declared_types(schema: Mapping[str, JsonValue]) -> list[str] | None:
    """Return the values of `type` as a list, or ``None`` when it is missing or malformed."""
    value = schema.get("type")
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [str(v) for v in value]
    return None


def _has_duplicates(values: Sequence[JsonValue]) -> bool:
    seen: list[JsonValue] = []
    for value in values:
        if any(json_equal(value, other) for other in seen):
            return True
        seen.append(value)
    return False


def escape(token: str) -> str:
    """Escape one reference token of a JSON pointer."""
    return token.replace("~", "~0").replace("/", "~1")


def _unescape(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


# --------------------------------------------------------------------------- structure


def iter_children(schema: Schema, pointer: str) -> Iterator[tuple[str, JsonValue, str]]:
    """Yield every direct subschema as (keyword, subschema, pointer); `$defs` included."""
    for key in _SCHEMA_MAPS:
        value = schema.get(key)
        if isinstance(value, dict):
            for name, child in value.items():
                yield key, child, f"{pointer}/{escape(key)}/{escape(name)}"
    for key in _SCHEMA_LISTS:
        value = schema.get(key)
        if isinstance(value, list):
            for index, child in enumerate(value):
                yield key, child, f"{pointer}/{key}/{index}"
    items = schema.get("items")
    if isinstance(items, list):
        for index, child in enumerate(items):
            yield "items", child, f"{pointer}/items/{index}"
    elif "items" in schema:
        yield "items", items, f"{pointer}/items"
    for key in _SCHEMA_SINGLE:
        if key in schema:
            yield key, schema[key], f"{pointer}/{key}"


def iter_refs(node: JsonValue, pointer: str = "") -> Iterator[tuple[str, str]]:
    """Yield every `$ref` string with the pointer of the keyword."""
    if not isinstance(node, dict):
        return
    ref = node.get("$ref")
    if isinstance(ref, str):
        yield f"{pointer}/$ref", ref
    for _key, child, where in iter_children(node, pointer):
        yield from iter_refs(child, where)


def resolve_pointer(document: JsonValue, fragment: str) -> JsonValue | None:
    """Return the value at the JSON pointer ``fragment`` (without ``#``), or ``None``."""
    node = document
    for raw in fragment.split("/")[1:] if fragment else []:
        token = _unescape(raw)
        if isinstance(node, dict) and token in node:
            node = node[token]
        elif isinstance(node, list) and token.isdecimal() and int(token) < len(node):
            node = node[int(token)]
        else:
            return None
    return node


@dataclass(frozen=True)
class Target:
    """Where a reference leads: the document, the pointer inside it and the schema there."""

    uri: str
    pointer: str
    node: JsonValue


class Documents:
    """The schema files that references can reach, keyed by identifier."""

    def __init__(self, documents: Mapping[str, JsonValue]) -> None:
        self.documents = documents

    def resolve(self, base: str, ref: str) -> Target | None:
        """Return the target of ``ref`` written in the document ``base``, or ``None``."""
        try:
            uri, fragment = urldefrag(urljoin(base, ref))
        except ValueError:
            return None
        if uri not in self.documents:
            return None
        node = resolve_pointer(self.documents[uri], fragment)
        return None if node is None else Target(uri, fragment, node)

    def deref(self, base: str, node: JsonValue) -> tuple[str, JsonValue]:
        """Follow `$ref` until a schema that is not a reference, however long the chain.

        A reference that does not resolve, and a cycle of references, end the chain at the
        reference itself: other rules reject both.
        """
        seen: set[tuple[str, str]] = set()
        while isinstance(node, dict) and isinstance(ref := node.get("$ref"), str):
            target = self.resolve(base, ref)
            if target is None or (target.uri, target.pointer) in seen:
                break
            seen.add((target.uri, target.pointer))
            base, node = target.uri, target.node
        return base, node

    def type_set(self, base: str, node: JsonValue, depth: int = 0) -> frozenset[str]:
        """Return the JSON types a schema admits; `number` stands for non-integers."""
        base, resolved = self.deref(base, node)
        if not isinstance(resolved, dict) or depth > _MAX_DEPTH:
            return EVERY_TYPE
        for key in ("anyOf", "oneOf"):
            branches = resolved.get(key)
            if isinstance(branches, list):
                return frozenset[str]().union(
                    *(self.type_set(base, branch, depth + 1) for branch in branches)
                )
        types = declared_types(resolved)
        enum = resolved.get("enum")
        literal: frozenset[str] | None = None
        if "const" in resolved:
            literal = _value_kinds(resolved["const"])
        elif isinstance(enum, list):
            literal = frozenset[str]().union(*(_value_kinds(v) for v in enum))
        if types is None:
            return EVERY_TYPE if literal is None else literal
        declared = set(types)
        if "number" in declared:
            declared.add("integer")
        if literal:
            return frozenset(literal & declared)
        return frozenset(declared)

    def discriminator(self, base: str, branches: Sequence[JsonValue]) -> str | None:
        """Return a property every branch requires and fixes by distinct `const` values."""
        resolved = [self.deref(base, branch) for branch in branches]
        objects = [(where, node) for where, node in resolved if isinstance(node, dict)]
        if len(objects) != len(resolved):
            return None
        candidates: set[str] | None = None
        for _where, branch in objects:
            required = branch.get("required")
            names = {str(n) for n in required} if isinstance(required, list) else set[str]()
            candidates = names if candidates is None else candidates & names
        for name in sorted(candidates or ()):
            values = [self._fixed(where, branch, name) for where, branch in objects]
            if all(value is not None for value in values) and not _has_duplicates(
                [value[0] for value in values if value is not None]
            ):
                return name
        return None

    def _fixed(self, base: str, branch: Schema, name: str) -> tuple[JsonValue] | None:
        properties = branch.get("properties")
        declared = properties.get(name) if isinstance(properties, dict) else None
        _, prop = self.deref(base, declared)
        if isinstance(prop, dict) and "const" in prop:
            return (prop["const"],)
        return None

    def union_problem(self, base: str, branches: list[JsonValue]) -> str | None:
        """Return ``None`` when the union is allowed, otherwise why it is not."""
        sets = [self.type_set(base, branch) for branch in branches]
        others = [types - {"object"} for types in sets]
        for i, first in enumerate(others):
            for second in others[i + 1 :]:
                if first & second:
                    common = ", ".join(sorted(first & second))
                    return f"two branches admit the same type ({common}) and cannot be told apart"
        objects = [i for i, types in enumerate(sets) if "object" in types]
        if len(objects) < 2:
            return None
        if any(sets[i] != frozenset({"object"}) for i in objects):
            return "a branch that admits objects also admits other types"
        if self.discriminator(base, [branches[i] for i in objects]) is None:
            return (
                "the object branches have no discriminator: no property that every branch "
                "requires and fixes by const to distinct values"
            )
        return None


def _unguarded_refs(node: JsonValue) -> Iterator[str]:
    """Yield the references a schema reaches without passing through a constructor."""
    if not isinstance(node, dict):
        return
    ref = node.get("$ref")
    if isinstance(ref, str):
        yield ref
    for key in ("anyOf", "oneOf", "allOf"):
        branches = node.get(key)
        if isinstance(branches, list):
            for branch in branches:
                yield from _unguarded_refs(branch)


# --------------------------------------------------------------------------- the walk


class _Linter:
    """The walk over one schema file."""

    def __init__(self, uri: str, root: JsonValue, documents: Documents) -> None:
        self.uri = uri
        self.root = root
        self.documents = documents
        self.out: list[Violation] = []

    def add(self, pointer: str, rule: str, message: str) -> None:
        self.out.append(Violation(pointer, rule, message))

    def run(self) -> list[Violation]:
        self.schema(self.root, "", root=True)
        self.references()
        self.recursion()
        self.unions(self.root, "")
        return self.out

    # ------------------------------------------------------------------ kinds of schema

    def schema(self, node: JsonValue, pointer: str, *, root: bool = False) -> None:
        if not isinstance(node, dict):
            self.add(pointer, "value", "a schema is an object; true and false are not allowed")
            return
        self.keywords(node, pointer, root=root)
        if root:
            self.root_keywords(node, pointer)
        self.annotations(node, pointer)
        unions = [k for k in ("anyOf", "oneOf") if k in node]
        if "$ref" in node:
            self.ref(node, pointer)
        if unions:
            self.union(node, pointer, unions)
        if "type" in node:
            self.typed(node, pointer, declared_types(node))
        elif "$ref" not in node and not unions:
            for key in node:
                if key in _ASSERTIONS:
                    message = f"{key} needs a type beside it"
                    self.add(f"{pointer}/{escape(key)}", "untyped-assertion", message)
            self.literal(node, pointer, None)
        self.children(node, pointer)

    def keywords(self, schema: Schema, pointer: str, *, root: bool) -> None:
        for key in schema:
            where = f"{pointer}/{escape(key)}"
            if key in FORBIDDEN_KEYWORDS:
                self.add(where, "keyword", FORBIDDEN_KEYWORDS[key])
            elif key not in PROFILE_KEYWORDS:
                self.add(where, "keyword", f"{key!r} is not a keyword of the profile")
            elif key in ROOT_ONLY and not root:
                self.add(where, "root-keyword", f"{key} is allowed only at the root")

    def root_keywords(self, schema: Schema, pointer: str) -> None:
        dialect = schema.get("$schema")
        if dialect is not None and dialect != DIALECT:
            self.add(f"{pointer}/$schema", "dialect", f"$schema {dialect!r} is not 2020-12")
        if "$id" in schema and not (isinstance(schema["$id"], str) and schema["$id"]):
            self.add(f"{pointer}/$id", "value", "$id is a non-empty string")
        defs = schema.get("$defs")
        if defs is not None and not isinstance(defs, dict):
            self.add(f"{pointer}/$defs", "value", "$defs is an object")
        elif isinstance(defs, dict):
            for name in defs:
                if not DEF_NAME.match(name):
                    message = f"definition name {name!r} is not a profile name"
                    self.add(f"{pointer}/$defs/{escape(name)}", "def-name", message)

    def annotations(self, schema: Schema, pointer: str) -> None:
        kinds: dict[str, type] = {
            "title": str, "description": str, "$comment": str, "examples": list,
            "deprecated": bool, "readOnly": bool, "writeOnly": bool,
        }  # fmt: skip
        for key, kind in kinds.items():
            if key in schema and not isinstance(schema[key], kind):
                self.add(f"{pointer}/{key}", "value", f"{key} has the wrong type")

    def ref(self, schema: Schema, pointer: str) -> None:
        ref = schema["$ref"]
        if not isinstance(ref, str) or not _REFERENCE.match(ref):
            reason = "; recursion must refer to a named definition" if ref == "#" else ""
            message = f"$ref {ref!r} is not #/$defs/<name> or a schema file path{reason}"
            self.add(f"{pointer}/$ref", "ref-form", message)
        for key in schema:
            if key in PROFILE_KEYWORDS and key not in ANNOTATIONS | ROOT_ONLY | {"$ref"}:
                message = f"{key} beside $ref; only annotations may stand beside a reference"
                self.add(f"{pointer}/{escape(key)}", "ref-sibling", message)

    def union(self, schema: Schema, pointer: str, unions: Sequence[str]) -> None:
        if len(unions) > 1 or "$ref" in schema:
            self.add(pointer, "union-form", "a schema is a reference, or one union, not both")
        for key in unions:
            branches = schema[key]
            if not isinstance(branches, list) or len(branches) < 2:
                self.add(f"{pointer}/{key}", "union-form", f"{key} lists two or more schemas")
        allowed = ANNOTATIONS | ROOT_ONLY | {"anyOf", "oneOf", "$ref"}
        for key in schema:
            if key in PROFILE_KEYWORDS and key not in allowed:
                message = f"{key} beside {unions[0]}; only annotations may stand beside a union"
                self.add(f"{pointer}/{escape(key)}", "union-form", message)

    def typed(self, schema: Schema, pointer: str, types: list[str] | None) -> None:
        if (
            types is None
            or (isinstance(schema["type"], list) and len(types) != 2)
            or len(set(types)) != len(types)
            or any(t not in TYPES for t in types)
            or (len(types) == 2 and "null" not in types)
        ):
            message = f"type {schema['type']!r} is not one JSON type, alone or with null"
            self.add(f"{pointer}/type", "type", message)
            return
        main = next((t for t in types if t != "null"), "null")
        allowed = KEYWORDS_BY_TYPE[main] | ANNOTATIONS | ROOT_ONLY | {"type"}
        for key in schema:
            if key in PROFILE_KEYWORDS and key not in allowed:
                message = f"{key} does not apply to type {main}"
                self.add(f"{pointer}/{escape(key)}", "keyword-type", message)
        self.literal(schema, pointer, main)
        checks: dict[str, Callable[[Schema, str], None]] = {
            "string": self.string,
            "number": self.number,
            "integer": self.number,
            "array": self.array,
            "object": self.object_schema,
        }
        if main in checks:
            checks[main](schema, pointer)

    def literal(self, schema: Schema, pointer: str, main: str | None) -> None:
        if isinstance(schema.get("const"), dict | list):
            self.add(f"{pointer}/const", "literal", "const is a scalar")
        enum = schema.get("enum")
        if "enum" in schema:
            self.enum(schema, pointer, enum)
        if main is None:
            return
        types = set(declared_types(schema) or [])
        values: list[JsonValue] = [schema["const"]] if "const" in schema else []
        values += enum if isinstance(enum, list) else []
        meta_kind = "number" if main == "integer" else main
        for value in values:
            if isinstance(value, dict | list):
                continue
            if value is not None and meta_kind not in value_types(value):
                self.add(pointer, "literal", f"value {value!r} is not of type {main}")
            elif not value_types(value) & types:
                self.add(pointer, "literal-type", f"value {value!r} is not of type {main}")

    def enum(self, schema: Schema, pointer: str, enum: JsonValue) -> None:
        if not isinstance(enum, list) or not enum:
            self.add(f"{pointer}/enum", "literal", "enum is a non-empty list")
        elif any(isinstance(v, dict | list) for v in enum):
            self.add(f"{pointer}/enum", "literal", "enum values are scalars")
        elif _has_duplicates(enum):
            self.add(f"{pointer}/enum", "literal", "enum values are distinct")
        elif "const" in schema and not any(json_equal(schema["const"], v) for v in enum):
            message = (
                f"const {schema['const']!r} is not one of the enum values; "
                "the schema admits no value"
            )
            self.add(pointer, "literal-overlap", message)

    def string(self, schema: Schema, pointer: str) -> None:
        for key in ("minLength", "maxLength"):
            if key in schema and not _count(schema[key]):
                self.add(f"{pointer}/{key}", "value", f"{key} is a non-negative integer")
        if "format" in schema and schema["format"] not in FORMATS:
            message = f"format {schema['format']!r} is not recognised by the profile"
            self.add(f"{pointer}/format", "format", message)
        for key in ("contentEncoding", "contentMediaType"):
            if key in schema and not isinstance(schema[key], str):
                self.add(f"{pointer}/{key}", "value", f"{key} is a string")
        if "pattern" in schema:
            self.pattern(schema["pattern"], f"{pointer}/pattern")
        self.bounds(schema, pointer, "minLength", "maxLength")

    def pattern(self, value: JsonValue, pointer: str) -> None:
        if not isinstance(value, str):
            self.add(pointer, "value", "pattern is a string")
            return
        reason = pattern_problem(value)
        if reason is not None:
            self.add(pointer, "pattern", f"pattern {value!r} is not portable: {reason}")

    def number(self, schema: Schema, pointer: str) -> None:
        for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"):
            if key in schema and not is_number(schema[key]):
                self.add(f"{pointer}/{key}", "value", f"{key} is a number")
        step = schema.get("multipleOf")
        if is_number(step) and step <= 0:
            self.add(f"{pointer}/multipleOf", "value", "multipleOf is greater than 0")
        lows = [(v, k == "exclusiveMinimum") for k in ("minimum", "exclusiveMinimum")
                if is_number(v := schema.get(k))]  # fmt: skip
        highs = [(v, k == "exclusiveMaximum") for k in ("maximum", "exclusiveMaximum")
                 if is_number(v := schema.get(k))]  # fmt: skip
        if not lows or not highs:
            return
        low = max(value for value, _ in lows)
        high = min(value for value, _ in highs)
        exclusive = any(e and v == low for v, e in lows) or any(e and v == high for v, e in highs)
        if low > high or (low == high and exclusive):
            self.add(pointer, "bounds", "the numeric bounds admit no value")

    def array(self, schema: Schema, pointer: str) -> None:
        for key in ("minItems", "maxItems"):
            if key in schema and not _count(schema[key]):
                self.add(f"{pointer}/{key}", "value", f"{key} is a non-negative integer")
        if "uniqueItems" in schema and not isinstance(schema["uniqueItems"], bool):
            self.add(f"{pointer}/uniqueItems", "value", "uniqueItems is a boolean")
        items = schema.get("items")
        if isinstance(items, list):
            message = "items as a list is the draft 7 tuple form; use prefixItems"
            self.add(f"{pointer}/items", "keyword", message)
        elif items is True:
            self.add(f"{pointer}/items", "items-form", "items is a schema or false, not true")
        elif items is False and "prefixItems" not in schema:
            self.add(f"{pointer}/items", "items-false", "items: false without prefixItems")
        prefix = schema.get("prefixItems")
        if prefix is not None and (not isinstance(prefix, list) or not prefix):
            self.add(f"{pointer}/prefixItems", "items-form", "prefixItems is a non-empty list")
        self.bounds(schema, pointer, "minItems", "maxItems")

    def object_schema(self, schema: Schema, pointer: str) -> None:
        additional = schema.get("additionalProperties")
        if "additionalProperties" not in schema:
            message = "an object schema states additionalProperties (false, true or a schema)"
            self.add(pointer, "object-closure", message)
        elif isinstance(additional, dict):
            for key in ("properties", "required"):
                if key in schema:
                    message = f"{key} beside additionalProperties: <schema>; a map has no members"
                    self.add(f"{pointer}/{key}", "map-form", message)
        elif not isinstance(additional, bool):
            self.add(f"{pointer}/additionalProperties", "value", "a boolean or a schema")
        if "propertyNames" in schema:
            if not isinstance(additional, dict):
                message = "propertyNames is allowed only on a map"
                self.add(f"{pointer}/propertyNames", "map-form", message)
            self.key_schema(schema["propertyNames"], f"{pointer}/propertyNames")
        properties = schema.get("properties")
        if properties is not None and not isinstance(properties, dict):
            self.add(f"{pointer}/properties", "value", "properties is an object")
        if "required" in schema:
            declared = properties if isinstance(properties, dict) else {}
            self.required(
                schema["required"], declared, pointer, is_map=isinstance(additional, dict)
            )

    def required(
        self, required: JsonValue, declared: Schema, pointer: str, *, is_map: bool
    ) -> None:
        if not isinstance(required, list) or not all(isinstance(n, str) for n in required):
            self.add(f"{pointer}/required", "value", "required is a list of names")
        elif len({str(n) for n in required}) != len(required):
            self.add(f"{pointer}/required", "value", "required names are distinct")
        elif not is_map:
            for name in required:
                if name not in declared:
                    message = f"required property {name!r} is not declared in properties"
                    self.add(f"{pointer}/required", "required-declared", message)

    def key_schema(self, node: JsonValue, pointer: str) -> None:
        if not isinstance(node, dict):
            self.add(pointer, "value", "propertyNames is a schema object")
            return
        for key in node:
            if key not in _KEY_KEYWORDS:
                message = f"{key} is not allowed in propertyNames"
                self.add(f"{pointer}/{escape(key)}", "keyword", message)
        if "type" in node and node["type"] != "string":
            self.add(f"{pointer}/type", "type", "the keys of a map are strings")
        if "pattern" in node:
            self.pattern(node["pattern"], f"{pointer}/pattern")
        self.bounds(node, pointer, "minLength", "maxLength")

    def bounds(self, schema: Schema, pointer: str, low: str, high: str) -> None:
        a, b = schema.get(low), schema.get(high)
        if _count(a) and _count(b) and a > b:
            self.add(pointer, "bounds", f"{low} is greater than {high}")

    def children(self, schema: Schema, pointer: str) -> None:
        for key, child, where in iter_children(schema, pointer):
            skipped = (
                (key == "items" and child is False)
                or (key in FORBIDDEN_KEYWORDS and isinstance(child, bool))
                or (key == "additionalProperties" and isinstance(child, bool))
                or key in ("propertyNames", "$defs")
            )
            if not skipped:
                self.schema(child, where)
        defs = schema.get("$defs")
        if isinstance(defs, dict) and pointer == "":
            for name, child in defs.items():
                self.schema(child, f"/$defs/{escape(name)}")

    # ------------------------------------------------------------------ code rules

    def references(self) -> None:
        """Every reference resolves to a schema object."""
        for pointer, ref in iter_refs(self.root):
            if not _REFERENCE.match(ref):
                continue  # `ref-form` already rejects it
            target = self.documents.resolve(self.uri, ref)
            if target is None or not isinstance(target.node, dict):
                self.add(pointer, "ref-resolves", f"$ref {ref!r} does not resolve to a schema")

    def recursion(self) -> None:
        """Every cycle of references through this file's root or definitions is guarded.

        The root of the document is a place of the graph like each definition: a `$ref`
        of a root, to a definition or to the root of another file, is an edge too, so a
        cycle between the roots of two files is found from either of them.
        """
        if self._reaches((self.uri, "")):
            message = (
                "the root of the schema refers to itself without passing through "
                "properties, items or a map"
            )
            self.add("", "recursion", message)
        defs = self.root.get("$defs") if isinstance(self.root, dict) else None
        if not isinstance(defs, dict):
            return
        for name in defs:
            start = (self.uri, f"/$defs/{escape(name)}")
            if self._reaches(start):
                message = (
                    f"definition {name!r} refers to itself without passing through "
                    "properties, items or a map"
                )
                self.add(f"/$defs/{escape(name)}", "recursion", message)

    def _reaches(self, start: tuple[str, str]) -> bool:
        stack = self._edges(start)
        seen: set[tuple[str, str]] = set()
        while stack:
            place = stack.pop()
            if place == start:
                return True
            if place not in seen:
                seen.add(place)
                stack.extend(self._edges(place))
        return False

    def _edges(self, place: tuple[str, str]) -> list[tuple[str, str]]:
        uri, pointer = place
        document = self.documents.documents.get(uri)
        node = resolve_pointer(document, pointer) if document is not None else None
        edges: list[tuple[str, str]] = []
        for ref in _unguarded_refs(node):
            target = self.documents.resolve(uri, ref)
            if target is not None:
                edges.append((target.uri, target.pointer))
        return edges

    def unions(self, node: JsonValue, pointer: str) -> None:
        if not isinstance(node, dict):
            return
        for key in ("anyOf", "oneOf"):
            branches = node.get(key)
            if isinstance(branches, list) and len(branches) >= 2:
                reason = self.documents.union_problem(self.uri, branches)
                if reason:
                    self.add(f"{pointer}/{key}", "union", reason)
        for _key, child, where in iter_children(node, pointer):
            self.unions(child, where)


def lint(uri: str, schema: JsonValue, documents: Documents) -> list[Violation]:
    """Return every violation of the walk and the code rules, without the meta-schema."""
    return sorted(set(_Linter(uri, schema, documents).run()))
