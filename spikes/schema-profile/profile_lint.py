"""Decide whether a JSON Schema is within the ProcessGrid profile.

Membership is decided by two parts together: the meta-schema
`profiles/json-schema-profile.schema.json`, and the rules a JSON Schema cannot express,
which this module checks by code (`CODE_RULES`). `lint` runs both and returns every
violation; a schema is in the profile when the list is empty.

Besides the code rules, `lint` walks the schema and explains, keyword by keyword, why the
meta-schema rejects it: the meta-schema's own verdict says only that no kind of schema
matched. Those explanations carry the rule ids of `META_RULES`; the tests check that the
walk and the meta-schema agree on every schema they see.

Usage: python profile_lint.py SCHEMA.json ...
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

import regex_subset
from canonical import load_json

HERE = Path(__file__).resolve().parent
DEF_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
META_SCHEMA_PATH = HERE.parent.parent / "profiles" / "json-schema-profile.schema.json"

type Schema = dict[str, Any]

ANNOTATIONS = frozenset(
    {"title", "description", "default", "examples", "deprecated", "readOnly", "writeOnly"}
    | {"$comment"}
)
ROOT_ONLY = frozenset({"$schema", "$id", "$defs"})
FORMATS = frozenset(
    {"date", "time", "date-time", "duration", "email", "uri", "uuid", "ipv4", "ipv6", "hostname"}
)
TYPES = frozenset({"null", "boolean", "string", "number", "integer", "array", "object"})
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

# Keywords of JSON Schema 2020-12 (and of neighbours emitters use) that the profile leaves
# out, with the reason.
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

META_RULES = {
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
    "pattern-tokens": "A pattern consists of tokens of the portable regular-expression subset.",
    "value": "Keyword values have the types JSON Schema gives them.",
    "def-name": "A definition name starts with a letter and has letters, digits, _ . - only.",
}

CODE_RULES = {
    "pattern": "A pattern is in the portable regular-expression subset.",
    "union": "A union is discriminated or its branches have pairwise disjoint types.",
    "ref-resolves": "A $ref resolves to a definition.",
    "recursion": "Every cycle of references passes through properties, items or a map.",
    "required-declared": "Every required property is declared in properties.",
    "literal-type": "const and enum values have the declared type.",
    "literal-overlap": "const beside enum is one of the enum values, so the schema admits one.",
    "items-false": "items: false appears only after prefixItems.",
    "bounds": "Lower bounds do not exceed upper bounds.",
}


@dataclass(frozen=True)
class Violation:
    pointer: str
    rule: str
    message: str

    def __str__(self) -> str:
        return f"#{self.pointer}: [{self.rule}] {self.message}"


def as_schema(value: object) -> Schema | None:
    """The value as a schema object, or None when it is not a JSON object."""
    return cast("Schema", value) if isinstance(value, dict) else None


def as_list(value: object) -> list[object] | None:
    """The value as a list, or None when it is not a JSON array."""
    return cast("list[object]", value) if isinstance(value, list) else None


def escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


@cache
def _meta_validator() -> Draft202012Validator:
    meta = json.loads(META_SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(meta)


def meta_schema_errors(schema: object) -> list[Violation]:
    """The failures of the meta-schema, reduced to the deepest location of each."""
    validator: Any = _meta_validator()
    errors = sorted(validator.iter_errors(schema), key=lambda e: [str(p) for p in e.path])
    out: list[Violation] = []
    for error in errors:
        pointer = "".join(f"/{escape(str(p))}" for p in error.absolute_path)
        out.append(Violation(pointer, "meta-schema", error.message[:200]))
    return out


def is_number(value: object) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def exact(value: object) -> Fraction:
    """The exact value of a JSON number as written (floats by their shortest repr)."""
    if isinstance(value, bool):
        msg = "a boolean is not a number"
        raise TypeError(msg)
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        return Fraction(Decimal(repr(value)))
    if isinstance(value, Decimal):
        return Fraction(value)
    msg = f"not a number: {value!r}"
    raise TypeError(msg)


def json_equal(a: object, b: object) -> bool:
    """Equality of JSON values: numbers mathematically, booleans apart from numbers."""
    same_type = type(a) is type(b)
    if is_number(a) and is_number(b):
        return exact(a) == exact(b)
    if isinstance(a, list) and isinstance(b, list):
        xs, ys = cast("list[object]", a), cast("list[object]", b)
        return len(xs) == len(ys) and all(json_equal(x, y) for x, y in zip(xs, ys, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        da, db = cast("dict[str, object]", a), cast("dict[str, object]", b)
        return set(da) == set(db) and all(json_equal(da[k], db[k]) for k in da)
    return same_type and a == b


def is_integer_value(value: object) -> bool:
    if isinstance(value, bool) or not is_number(value):
        return False
    return Decimal(str(value)) == Decimal(str(value)).to_integral_value()


def value_types(value: object) -> frozenset[str]:
    """The profile types a scalar value belongs to."""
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


def declared_types(schema: Mapping[str, Any]) -> list[str] | None:
    """The values of `type` as a list, or None when it is missing or malformed."""
    value = schema.get("type")
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in cast("list[object]", value)):
        return cast("list[str]", value)
    return None


# --- the walk that explains the meta-schema ---------------------------------------------


class _Linter:
    def __init__(self, root: object) -> None:
        self.root = root
        self.out: list[Violation] = []

    def add(self, pointer: str, rule: str, message: str) -> None:
        self.out.append(Violation(pointer, rule, message))

    @property
    def defs(self) -> Mapping[str, Any]:
        root = as_schema(self.root)
        defs = as_schema(root.get("$defs")) if root is not None else None
        return defs if defs is not None else {}

    def run(self) -> list[Violation]:
        self.schema(self.root, "", root=True)
        self.recursion()
        return self.out

    def schema(self, node: object, pointer: str, *, root: bool = False) -> None:
        if not isinstance(node, dict):
            self.add(pointer, "value", "a schema is an object; true and false are not allowed")
            return
        schema = cast("Schema", node)
        for key in schema:
            where = f"{pointer}/{escape(key)}"
            if key in FORBIDDEN_KEYWORDS:
                self.add(where, "keyword", FORBIDDEN_KEYWORDS[key])
            elif key not in PROFILE_KEYWORDS:
                self.add(where, "keyword", f"{key!r} is not a keyword of the profile")
            elif key in ROOT_ONLY and not root:
                self.add(where, "root-keyword", f"{key} is allowed only at the root")
        if root:
            self.root_keywords(schema, pointer)
        self.annotations(schema, pointer)
        has_ref = "$ref" in schema
        unions = [k for k in ("anyOf", "oneOf") if k in schema]
        types = declared_types(schema)
        if has_ref:
            self.ref(schema, pointer)
        if unions:
            self.union(schema, pointer, unions, has_ref=has_ref)
        if "type" in schema:
            self.typed(schema, pointer, types)
        elif not has_ref and not unions:
            for key in schema:
                if key in PROFILE_KEYWORDS - ANNOTATIONS - ROOT_ONLY - {"const", "enum"}:
                    self.add(
                        f"{pointer}/{escape(key)}",
                        "untyped-assertion",
                        f"{key} needs a type beside it",
                    )
            self.literal(schema, pointer, None)
        self.children(schema, pointer)

    def root_keywords(self, schema: Schema, pointer: str) -> None:
        dialect = schema.get("$schema")
        if dialect is not None and dialect != "https://json-schema.org/draft/2020-12/schema":
            self.add(f"{pointer}/$schema", "dialect", f"$schema {dialect!r} is not 2020-12")
        if "$id" in schema and not (isinstance(schema["$id"], str) and schema["$id"]):
            self.add(f"{pointer}/$id", "value", "$id is a non-empty string")
        defs = schema.get("$defs")
        if defs is not None and not isinstance(defs, dict):
            self.add(f"{pointer}/$defs", "value", "$defs is an object")
        elif isinstance(defs, dict):
            for name in cast("Schema", defs):
                if not DEF_NAME.match(name):
                    self.add(
                        f"{pointer}/$defs/{escape(name)}",
                        "def-name",
                        f"definition name {name!r} is not a profile name",
                    )

    def annotations(self, schema: Schema, pointer: str) -> None:
        kinds: dict[str, type | tuple[type, ...]] = {
            "title": str, "description": str, "$comment": str, "examples": list,
            "deprecated": bool, "readOnly": bool, "writeOnly": bool,
        }  # fmt: skip
        for key, kind in kinds.items():
            if key in schema and not isinstance(schema[key], kind):
                self.add(f"{pointer}/{key}", "value", f"{key} has the wrong type")

    def ref(self, schema: Schema, pointer: str) -> None:
        ref = schema["$ref"]
        meta = cast("Schema", _meta_validator().schema)
        ref_pattern = meta["$defs"]["reference"]["properties"]["$ref"]["pattern"]
        if not isinstance(ref, str) or not re.match(ref_pattern, ref):
            reason = "recursion must refer to a named definition" if ref == "#" else ""
            self.add(
                f"{pointer}/$ref",
                "ref-form",
                f"$ref {ref!r} is not #/$defs/<name> or a schema file path {reason}".strip(),
            )
        for key in schema:
            if key not in ANNOTATIONS | ROOT_ONLY | {"$ref"} and key in PROFILE_KEYWORDS:
                self.add(
                    f"{pointer}/{escape(key)}",
                    "ref-sibling",
                    f"{key} beside $ref; only annotations may stand beside a reference",
                )

    def union(self, schema: Schema, pointer: str, unions: Sequence[str], *, has_ref: bool) -> None:
        if len(unions) > 1 or has_ref:
            self.add(pointer, "union-form", "a schema is a reference, or one union, not both")
        for key in unions:
            branches = schema[key]
            if not isinstance(branches, list) or len(cast("list[object]", branches)) < 2:
                self.add(f"{pointer}/{key}", "union-form", f"{key} lists two or more schemas")
        for key in schema:
            if key not in ANNOTATIONS | ROOT_ONLY | {"anyOf", "oneOf"} and key in PROFILE_KEYWORDS:
                self.add(
                    f"{pointer}/{escape(key)}",
                    "union-form",
                    f"{key} beside {unions[0]}; only annotations may stand beside a union",
                )

    def typed(self, schema: Schema, pointer: str, types: list[str] | None) -> None:
        if (
            types is None
            or (isinstance(schema["type"], list) and len(types) != 2)
            or len(set(types)) != len(types)
            or any(t not in TYPES for t in types)
            or (len(types) == 2 and "null" not in types)
        ):
            self.add(
                f"{pointer}/type",
                "type",
                f"type {schema['type']!r} is not one JSON type, alone or with null",
            )
            return
        main = next((t for t in types if t != "null"), "null")
        allowed = KEYWORDS_BY_TYPE[main] | ANNOTATIONS | ROOT_ONLY | {"type"}
        for key in schema:
            if key in PROFILE_KEYWORDS and key not in allowed:
                self.add(
                    f"{pointer}/{escape(key)}",
                    "keyword-type",
                    f"{key} does not apply to type {main}",
                )
        self.literal(schema, pointer, main)
        if main == "string":
            self.string(schema, pointer)
        elif main in ("number", "integer"):
            self.number(schema, pointer)
        elif main == "array":
            self.array(schema, pointer)
        elif main == "object":
            self.object_schema(schema, pointer)

    def literal(self, schema: Schema, pointer: str, main: str | None) -> None:
        if "const" in schema and isinstance(schema["const"], dict | list):
            self.add(f"{pointer}/const", "literal", "const is a scalar")
        if "enum" in schema:
            listed = as_list(schema["enum"])
            if not listed:
                self.add(f"{pointer}/enum", "literal", "enum is a non-empty list")
            elif any(isinstance(v, dict | list) for v in listed):
                self.add(f"{pointer}/enum", "literal", "enum values are scalars")
            elif _has_duplicates(listed):
                self.add(f"{pointer}/enum", "literal", "enum values are distinct")
            elif "const" in schema:
                const = cast("object", schema.get("const"))
                if not any(json_equal(const, v) for v in listed):
                    self.add(
                        pointer,
                        "literal-overlap",
                        f"const {const!r} is not one of the enum values; "
                        "the schema admits no value",
                    )
        if main is None:
            return
        types = set(declared_types(schema) or [])
        values: list[object] = [schema["const"]] if "const" in schema else []
        values += as_list(schema.get("enum")) or []
        for value in values:
            if isinstance(value, dict | list):
                continue
            meta_kind = "number" if main == "integer" else main
            if value is not None and meta_kind not in value_types(value):
                self.add(pointer, "literal", f"value {value!r} is not of type {main}")
            elif not value_types(value) & types:
                self.add(pointer, "literal-type", f"value {value!r} is not of type {main}")

    def string(self, schema: Schema, pointer: str) -> None:
        for key in ("minLength", "maxLength"):
            if key in schema and not _count(schema[key]):
                self.add(f"{pointer}/{key}", "value", f"{key} is a non-negative integer")
        if "format" in schema and schema["format"] not in FORMATS:
            self.add(
                f"{pointer}/format",
                "format",
                f"format {schema['format']!r} is not recognised by the profile",
            )
        for key in ("contentEncoding", "contentMediaType"):
            if key in schema and not isinstance(schema[key], str):
                self.add(f"{pointer}/{key}", "value", f"{key} is a string")
        if "pattern" in schema:
            self.pattern(schema["pattern"], f"{pointer}/pattern")
        self.bounds(schema, pointer, "minLength", "maxLength")

    def pattern(self, value: object, pointer: str) -> None:
        if not isinstance(value, str):
            self.add(pointer, "value", "pattern is a string")
            return
        if not _tokens_ok(value):
            self.add(pointer, "pattern-tokens", "pattern has a token outside the portable subset")
        reason = regex_subset.check(value)
        if reason is not None:
            self.add(pointer, "pattern", f"pattern {value!r} is not portable: {reason}")

    def number(self, schema: Schema, pointer: str) -> None:
        for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"):
            if key in schema and not is_number(schema[key]):
                self.add(f"{pointer}/{key}", "value", f"{key} is a number")
        if "multipleOf" in schema and is_number(schema["multipleOf"]) and schema["multipleOf"] <= 0:
            self.add(f"{pointer}/multipleOf", "value", "multipleOf is greater than 0")
        low = [schema[k] for k in ("minimum", "exclusiveMinimum") if is_number(schema.get(k))]
        high = [schema[k] for k in ("maximum", "exclusiveMaximum") if is_number(schema.get(k))]
        if low and high:
            lo, hi = max(low), min(high)
            exclusive = (is_number(schema.get("exclusiveMinimum")) and schema["exclusiveMinimum"]
                         == lo) or (is_number(schema.get("exclusiveMaximum"))
                                    and schema["exclusiveMaximum"] == hi)  # fmt: skip
            if lo > hi or (lo == hi and exclusive):
                self.add(pointer, "bounds", "the numeric bounds admit no value")

    def array(self, schema: Schema, pointer: str) -> None:
        for key in ("minItems", "maxItems"):
            if key in schema and not _count(schema[key]):
                self.add(f"{pointer}/{key}", "value", f"{key} is a non-negative integer")
        if "uniqueItems" in schema and not isinstance(schema["uniqueItems"], bool):
            self.add(f"{pointer}/uniqueItems", "value", "uniqueItems is a boolean")
        items = schema.get("items")
        if isinstance(items, list):
            self.add(
                f"{pointer}/items",
                "keyword",
                "items as a list is the draft 7 tuple form; use prefixItems",
            )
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
            self.add(
                pointer,
                "object-closure",
                "an object schema states additionalProperties (false, true or a schema)",
            )
        elif isinstance(additional, dict):
            for key in ("properties", "required"):
                if key in schema:
                    self.add(
                        f"{pointer}/{key}",
                        "map-form",
                        f"{key} beside additionalProperties: <schema>; a map has no members",
                    )
        elif not isinstance(additional, bool):
            self.add(f"{pointer}/additionalProperties", "value", "a boolean or a schema")
        if "propertyNames" in schema:
            if not isinstance(additional, dict):
                self.add(
                    f"{pointer}/propertyNames", "map-form", "propertyNames is allowed only on a map"
                )
            self.key_schema(schema["propertyNames"], f"{pointer}/propertyNames")
        properties = schema.get("properties")
        if properties is not None and not isinstance(properties, dict):
            self.add(f"{pointer}/properties", "value", "properties is an object")
            properties = None
        required = schema.get("required")
        if required is not None:
            names = cast("list[object]", required) if isinstance(required, list) else None
            if names is None or not all(isinstance(n, str) for n in names):
                self.add(f"{pointer}/required", "value", "required is a list of names")
            elif len(set(cast("list[str]", names))) != len(names):
                self.add(f"{pointer}/required", "value", "required names are distinct")
            elif not isinstance(additional, dict):
                declared = cast("Schema", properties or {})
                for name in cast("list[str]", names):
                    if name not in declared:
                        self.add(
                            f"{pointer}/required",
                            "required-declared",
                            f"required property {name!r} is not declared in properties",
                        )

    def key_schema(self, node: object, pointer: str) -> None:
        if not isinstance(node, dict):
            self.add(pointer, "value", "propertyNames is a schema object")
            return
        schema = cast("Schema", node)
        for key in schema:
            if key not in {"type", "minLength", "maxLength", "pattern"} | ANNOTATIONS:
                self.add(
                    f"{pointer}/{escape(key)}", "keyword", f"{key} is not allowed in propertyNames"
                )
        if "type" in schema and schema["type"] != "string":
            self.add(f"{pointer}/type", "type", "the keys of a map are strings")
        if "pattern" in schema:
            self.pattern(schema["pattern"], f"{pointer}/pattern")
        self.bounds(schema, pointer, "minLength", "maxLength")

    def bounds(self, schema: Schema, pointer: str, low: str, high: str) -> None:
        a, b = schema.get(low), schema.get(high)
        if _count(a) and _count(b) and cast("int", a) > cast("int", b):
            self.add(pointer, "bounds", f"{low} is greater than {high}")

    def children(self, schema: Schema, pointer: str) -> None:
        for key, child, where in iter_children(schema, pointer):
            if key == "items" and child is False:
                continue
            if key in FORBIDDEN_KEYWORDS and isinstance(child, bool):
                continue
            if key == "additionalProperties" and isinstance(child, bool):
                continue
            if key == "propertyNames":
                continue
            if key == "$defs":
                continue
            self.schema(child, where)
        defs = schema.get("$defs")
        if isinstance(defs, dict) and pointer == "":
            for name, child in cast("Schema", defs).items():
                self.schema(child, f"/$defs/{escape(name)}")

    def recursion(self) -> None:
        """References resolve, and every cycle of them is guarded by a constructor."""
        defs = self.defs
        for pointer, ref in iter_refs(self.root):
            if ref.startswith("#") and resolve_local(self.root, ref) is None:
                self.add(pointer, "ref-resolves", f"$ref {ref!r} does not resolve")
        graph = {name: set(unguarded_refs(body)) for name, body in defs.items()}
        for name in graph:
            if _reaches(graph, name, name):
                self.add(
                    f"/$defs/{escape(name)}",
                    "recursion",
                    f"definition {name!r} refers to itself without passing through "
                    "properties, items or a map",
                )
        self.unions(self.root, "")

    def unions(self, node: object, pointer: str) -> None:
        if not isinstance(node, dict):
            return
        schema = cast("Schema", node)
        for key in ("anyOf", "oneOf"):
            branches = schema.get(key)
            if isinstance(branches, list) and len(cast("list[object]", branches)) >= 2:
                reason = union_problem(self.root, cast("list[object]", branches))
                if reason:
                    self.add(f"{pointer}/{key}", "union", reason)
        for _key, child, where in iter_children(schema, pointer):
            self.unions(child, where)


def _count(value: object) -> bool:
    return is_integer_value(value) and cast("int", value) >= 0


def _has_duplicates(values: list[object]) -> bool:
    seen: list[object] = []
    for value in values:
        if any(json_equal(value, other) for other in seen):
            return True
        seen.append(value)
    return False


def _tokens_ok(pattern: str) -> bool:
    meta = cast("Schema", _meta_validator().schema)
    return re.search(meta["$defs"]["portablePattern"]["pattern"], pattern) is not None


def _reaches(graph: Mapping[str, set[str]], start: str, goal: str) -> bool:
    stack, seen = list(graph.get(start, ())), set[str]()
    while stack:
        name = stack.pop()
        if name == goal:
            return True
        if name not in seen:
            seen.add(name)
            stack.extend(graph.get(name, ()))
    return False


# --- structure shared with the normaliser and the assignability check ------------------

SCHEMA_MAPS = ("properties", "$defs", "patternProperties", "dependentSchemas")
SCHEMA_LISTS = ("anyOf", "oneOf", "allOf", "prefixItems")
SCHEMA_SINGLE = (
    "not", "if", "then", "else", "contains", "propertyNames", "additionalProperties",
    "unevaluatedProperties", "unevaluatedItems", "additionalItems", "contentSchema",
)  # fmt: skip


def iter_children(schema: Schema, pointer: str) -> Iterator[tuple[str, object, str]]:
    """Every direct subschema: (keyword, subschema, pointer). `$defs` is included."""
    for key in SCHEMA_MAPS:
        value = schema.get(key)
        if isinstance(value, dict):
            for name, child in cast("Schema", value).items():
                yield key, child, f"{pointer}/{escape(key)}/{escape(name)}"
    for key in SCHEMA_LISTS:
        value = schema.get(key)
        if isinstance(value, list):
            for index, child in enumerate(cast("list[object]", value)):
                yield key, child, f"{pointer}/{key}/{index}"
    items = schema.get("items")
    if isinstance(items, list):
        for index, child in enumerate(cast("list[object]", items)):
            yield "items", child, f"{pointer}/items/{index}"
    elif "items" in schema:
        yield "items", items, f"{pointer}/items"
    for key in SCHEMA_SINGLE:
        if key in schema:
            yield key, schema[key], f"{pointer}/{key}"


def iter_refs(node: object, pointer: str = "") -> Iterator[tuple[str, str]]:
    """Every `$ref` string in the schema with the pointer of the schema holding it."""
    if not isinstance(node, dict):
        return
    schema = cast("Schema", node)
    ref = schema.get("$ref")
    if isinstance(ref, str):
        yield f"{pointer}/$ref", ref
    for _key, child, where in iter_children(schema, pointer):
        yield from iter_refs(child, where)


def resolve_local(root: object, ref: str) -> object | None:
    """The target of a local reference `#/...`, or None."""
    if not ref.startswith("#"):
        return None
    node: object = root
    for raw in [t for t in ref[1:].split("/") if t != ""] if ref != "#" else []:
        token = raw.replace("~1", "/").replace("~0", "~")
        mapping, items = as_schema(node), as_list(node)
        if mapping is not None and token in mapping:
            node = mapping[token]
        elif items is not None and token.isdigit() and int(token) < len(items):
            node = items[int(token)]
        else:
            return None
    return node


def def_name(ref: str) -> str | None:
    prefix = "#/$defs/"
    return (
        ref[len(prefix) :].replace("~1", "/").replace("~0", "~") if ref.startswith(prefix) else None
    )


def unguarded_refs(node: object) -> Iterator[str]:
    """Definitions a schema reaches without passing through a constructor."""
    if not isinstance(node, dict):
        return
    schema = cast("Schema", node)
    ref = schema.get("$ref")
    if isinstance(ref, str) and (name := def_name(ref)) is not None:
        yield name
    for key in ("anyOf", "oneOf", "allOf"):
        branches = schema.get(key)
        if isinstance(branches, list):
            for branch in cast("list[object]", branches):
                yield from unguarded_refs(branch)


def deref(root: object, node: object) -> object:
    """Follow `$ref` until a schema that is not a reference, however long the chain.

    A reference that does not resolve, or a cycle of references, ends the chain at the
    reference itself; the `ref-resolves` and `recursion` rules reject both."""
    seen: set[str] = set()
    while True:
        schema = as_schema(node)
        if schema is None or not isinstance(schema.get("$ref"), str):
            return node
        ref = cast("str", schema["$ref"])
        target = resolve_local(root, ref)
        if target is None or ref in seen:
            return node
        seen.add(ref)
        node = target


def type_set(root: object, node: object, depth: int = 0) -> frozenset[str]:
    """The JSON types a schema admits; `number` stands for numbers that are not integers."""
    everything = frozenset({"null", "boolean", "string", "number", "integer", "array", "object"})
    schema = as_schema(deref(root, node))
    if schema is None or depth > 32:
        return everything
    for key in ("anyOf", "oneOf"):
        branches = as_list(schema.get(key))
        if branches is not None:
            return frozenset[str]().union(*(type_set(root, b, depth + 1) for b in branches))
    types = declared_types(schema)
    enum = as_list(schema.get("enum"))
    result: frozenset[str]
    if "const" in schema:
        result = _value_kinds(schema["const"])
    elif enum is not None:
        result = frozenset[str]().union(*(_value_kinds(v) for v in enum))
    elif types is None:
        return everything
    else:
        result = frozenset()
    if types is not None:
        declared = set(types)
        if "number" in declared:
            declared.add("integer")
        if "const" in schema or "enum" in schema:
            return frozenset(result & declared) if result else frozenset(declared)
        return frozenset(declared)
    return result


def _value_kinds(value: object) -> frozenset[str]:
    if is_number(value):
        return frozenset({"integer"} if is_integer_value(value) else {"number"})
    return value_types(value)


def discriminator(root: object, branches: list[object]) -> str | None:
    """A property that every branch requires and fixes by const, with distinct values."""
    resolved = [deref(root, b) for b in branches]
    if not all(isinstance(b, dict) for b in resolved):
        return None
    objects = [cast("Schema", b) for b in resolved]
    candidates: set[str] | None = None
    for branch in objects:
        required = branch.get("required")
        names = set(cast("list[str]", required)) if isinstance(required, list) else set[str]()
        candidates = names if candidates is None else candidates & names
    for name in sorted(candidates or ()):
        values: list[object] = []
        for branch in objects:
            props = branch.get("properties")
            prop = deref(root, cast("Schema", props).get(name)) if isinstance(props, dict) else None
            if not isinstance(prop, dict) or "const" not in prop:
                break
            values.append(cast("Schema", prop)["const"])
        else:
            if not _has_duplicates(values):
                return name
    return None


def union_problem(root: object, branches: list[object]) -> str | None:
    """None when the union is allowed, otherwise why it is not."""
    sets = [type_set(root, b) for b in branches]
    objects = [b for b, s in zip(branches, sets, strict=True) if "object" in s]
    others = [(b, s - {"object"}) for b, s in zip(branches, sets, strict=True)]
    for i, (_b, a) in enumerate(others):
        for _c, b in others[i + 1 :]:
            if a & b:
                common = ", ".join(sorted(a & b))
                return f"two branches admit the same type ({common}) and cannot be told apart"
    if len(objects) > 1:
        if any(sets[branches.index(b)] != frozenset({"object"}) for b in objects):
            return "a branch that admits objects also admits other types"
        if discriminator(root, objects) is None:
            return (
                "the object branches have no discriminator: no property that every branch "
                "requires and fixes by const to distinct values"
            )
    return None


def lint(schema: object) -> list[Violation]:
    """Every violation of the profile: of the meta-schema and of the code rules."""
    found = meta_schema_errors(schema)
    found += _Linter(schema).run()
    return found


def in_profile(schema: object) -> bool:
    return not lint(schema)


def main(argv: list[str]) -> int:
    status = 0
    for name in argv[1:]:
        schema = load_json(Path(name))
        for violation in lint(schema):
            status = 1
            sys.stdout.write(f"{name}{violation}\n")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
