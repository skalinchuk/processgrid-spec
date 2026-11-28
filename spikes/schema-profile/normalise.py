"""Mechanical rewrites of what emitters produce into the profile.

`normalise(schema)` returns the rewritten schema and the identifiers of the rules that
fired. Every rule it applies is a rewrite whose result accepts the same instances as its
input — under the reading of JSON Schema the emitter meant (draft 7 for `items` as a
list). A construct for which no such rewrite exists is left as it is, so that the profile
check rejects it; `REJECTIONS` says why each of the constructs emitters were seen to
produce cannot be rewritten, and `normalise_in_full` also returns, for the constructs
left as they are on purpose, why.

A rule marked approximate in `RULES` changes which instances are accepted. It is not a
normalisation: it is applied only when asked for (`approximate=True`), and a schema that
is in the profile only after it does not describe what the emitted schema accepts.

Usage: python normalise.py [--approximate] SCHEMA.json   (prints the normalised schema)
"""

from __future__ import annotations

import copy
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from canonical import dumps, load_json
from profile_lint import (
    ANNOTATIONS,
    FORMATS,
    ROOT_ONLY,
    Schema,
    as_list,
    as_schema,
    declared_types,
    deref,
    iter_children,
    json_equal,
    union_problem,
    value_types,
)

DEF_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")


@dataclass(frozen=True)
class Rule:
    description: str
    exact: bool = True
    caveat: str = ""


RULES: dict[str, Rule] = {
    "explicit-open-object": Rule(
        "An object schema without additionalProperties gets additionalProperties: true, "
        "which is what the missing keyword means."
    ),
    "empty-additional-properties": Rule(
        "additionalProperties: {} (a schema that accepts everything) becomes true."
    ),
    "match-all-pattern-properties": Rule(
        "patternProperties with one pattern that matches every key (such as .* or ^, which "
        "match the empty prefix of any key), and nothing else, becomes additionalProperties: "
        "<schema> (a map)."
    ),
    "anchored-match-all-pattern-properties": Rule(
        "patternProperties with the one pattern ^.*$ (or ^(.*)$), and nothing else, becomes "
        "additionalProperties: <schema> (a map). Applied only when approximate rules are "
        "asked for.",
        exact=False,
        caveat="'.' does not match a line terminator, so a key that contains one is not "
        "matched by the pattern and was unconstrained before; after the rewrite it must match "
        "the value schema.",
    ),
    "draft7-tuple": Rule(
        "items as a list (draft 7) becomes prefixItems; additionalItems becomes items. "
        "Exact under the draft 7 reading the emitter intends; under 2020-12 the input is "
        "not a valid schema at all."
    ),
    "root-self-reference": Rule(
        'A reference to the root ("$ref": "#") is replaced by a reference to a named '
        "definition that holds the root schema."
    ),
    "id-reference": Rule(
        "A reference to the $id of a definition is replaced by its JSON pointer, and the "
        "embedded $id is dropped."
    ),
    "definition-name": Rule(
        "A definition name outside [A-Za-z][A-Za-z0-9_.-]* is renamed, and references follow."
    ),
    "allof-single": Rule("allOf with one member is replaced by the member."),
    "allof-merge-objects": Rule(
        "allOf of open object schemas becomes one open object schema with the union of "
        "their properties and required names. Only open members are merged: a closed member "
        "would reject the members of the others, which a merge would not."
    ),
    "nullable-type-array": Rule(
        'anyOf of a typed schema and {"type": "null"} becomes that schema with type '
        "[T, null]; a const or enum gains null."
    ),
    "const-union-to-enum": Rule(
        "A union whose branches are all literals becomes one enum: for anyOf, every value "
        "some branch admits; for oneOf, every value exactly one branch admits. A branch "
        "admits the values of its const and enum together that have its type."
    ),
    "const-within-enum": Rule(
        "const beside an enum that lists the same value: the enum is dropped. A const "
        "outside its enum admits no value and is left for the profile check to reject."
    ),
    "single-enum-to-const": Rule("enum with one value, and no const beside it, becomes const."),
    "flatten-union": Rule("anyOf nested directly in anyOf is flattened."),
    "oneof-to-anyof": Rule(
        "oneOf whose branches are discriminated or of disjoint types becomes anyOf: such "
        "branches never both match, so the two keywords accept the same instances."
    ),
    "drop-discriminator": Rule(
        "The OpenAPI keyword discriminator is dropped; JSON Schema ignores it."
    ),
    "drop-unrecognised-format": Rule(
        "A format the profile does not recognise is dropped. JSON Schema 2020-12 treats "
        "format as an annotation unless a validator opts in, and emitters use these values "
        "as hints."
    ),
}

APPROXIMATE_RULES = frozenset(rule_id for rule_id, rule in RULES.items() if not rule.exact)

REJECTIONS: dict[str, str] = {
    "pattern": "A regular expression outside the portable subset (a Unicode property escape, "
    "lookaround) cannot be rewritten: the equivalent expansions need Unicode tables or "
    "complementation, and the rewrite would no longer be mechanical.",
    "union": "A union of object types without a discriminator cannot be rewritten into a "
    "discriminated one: the instances do not say which branch they belong to.",
    "keyword": "patternProperties with a pattern that does not match every key, and no "
    "additionalProperties, leaves the other keys unconstrained; the profile's map constrains "
    "every key, so no profile schema accepts the same instances.",
    "type": "A type value that JSON Schema does not define (TypeBox emits type: rest for "
    "Type.Rest inside a tuple) is not a schema of anything; there is nothing to rewrite.",
}

MATCH_ALL_EXACT = frozenset({"", ".*", "^", "^.*", "(.*)", "^(.*)"})
MATCH_ALL_APPROXIMATE = frozenset({"^.*$", "^(.*)$"})

# Why a construct that one of the approximate rules would rewrite is left as it is.
DECLINED: dict[str, str] = {
    "anchored-match-all-pattern-properties": "patternProperties with the pattern ^.*$ is not "
    "rewritten into a map: '.' does not match a line terminator, so the pattern does not "
    "match a key that contains one, which the schema leaves unconstrained; a map would "
    "constrain it, and accept fewer objects.",
}


@dataclass(frozen=True)
class Normalised:
    """The outcome of normalisation."""

    schema: object
    # The rules that fired.
    fired: list[str]
    # Why constructs that only an approximate rule would rewrite were left as they are.
    declined: list[str]


def _is_annotation_only(schema: Schema) -> bool:
    """Only annotations, and the keywords of the root, which do not constrain the value."""
    return all(key in ANNOTATIONS | ROOT_ONLY for key in schema)


class _Normaliser:
    def __init__(self, schema: object, disabled: frozenset[str], *, approximate: bool) -> None:
        self.root: object = copy.deepcopy(schema)
        self.fired: set[str] = set()
        self.declined: set[str] = set()
        self.approximate = approximate
        inexact = frozenset[str]() if approximate else APPROXIMATE_RULES
        self.disabled: frozenset[str] = disabled | inexact

    def run(self) -> Normalised:
        if as_schema(self.root) is None:
            return Normalised(self.root, [], [])
        for _ in range(20):
            before = json.dumps(self.root, sort_keys=True, default=str)
            self.root_rules()
            self.root = self.walk(self.root)
            if json.dumps(self.root, sort_keys=True, default=str) == before:
                break
        return Normalised(
            self.root, sorted(self.fired), [DECLINED[r] for r in sorted(self.declined)]
        )

    # --- rules on the whole document ----------------------------------------------------

    def root_rules(self) -> None:
        root = cast("Schema", self.root)
        defs: Schema = root.setdefault("$defs", {})
        if "root-self-reference" not in self.disabled and self.references(root, "#"):
            name = self.fresh_name(str(root.get("title") or "Root"), defs)
            body = {k: v for k, v in root.items() if k not in ("$schema", "$id", "$defs")}
            for key in body:
                del root[key]
            defs[name] = body
            root["$ref"] = f"#/$defs/{name}"
            self.retarget(root, "#", f"#/$defs/{name}")
            self.fired.add("root-self-reference")
        for name, body in list(defs.items()):
            if "id-reference" in self.disabled:
                break
            definition = as_schema(body)
            if definition is not None and isinstance(definition.get("$id"), str):
                ident = cast("str", definition.pop("$id"))
                self.retarget(root, ident, f"#/$defs/{name}")
                self.fired.add("id-reference")
        for name in list(defs):
            if "definition-name" not in self.disabled and not DEF_NAME.match(name):
                new = self.fresh_name(name, defs)
                defs[new] = defs.pop(name)
                self.retarget(root, f"#/$defs/{name}", f"#/$defs/{new}")
                self.fired.add("definition-name")
        if not defs:
            del root["$defs"]

    def fresh_name(self, wanted: str, defs: Schema) -> str:
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", wanted)
        if not base or not base[0].isalpha():
            base = "D" + base
        name, n = base, 2
        while name in defs:
            name, n = f"{base}{n}", n + 1
        return name

    def references(self, node: object, ref: str) -> bool:
        if not isinstance(node, dict):
            return False
        schema = cast("Schema", node)
        if schema.get("$ref") == ref:
            return True
        return any(self.references(child, ref) for _k, child, _p in iter_children(schema, ""))

    def retarget(self, node: object, old: str, new: str) -> None:
        if not isinstance(node, dict):
            return
        schema = cast("Schema", node)
        if schema.get("$ref") == old:
            schema["$ref"] = new
        for _key, child, _pointer in iter_children(schema, ""):
            self.retarget(child, old, new)

    # --- rules on one subschema, applied bottom-up --------------------------------------

    def walk(self, node: object) -> object:
        if not isinstance(node, dict):
            return node
        schema = cast("Schema", node)
        for key in ("properties", "$defs", "patternProperties", "dependentSchemas"):
            if isinstance(schema.get(key), dict):
                schema[key] = {k: self.walk(v) for k, v in cast("Schema", schema[key]).items()}
        for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
            if isinstance(schema.get(key), list):
                schema[key] = [self.walk(v) for v in cast("list[object]", schema[key])]
        if isinstance(schema.get("items"), list):
            schema["items"] = [self.walk(v) for v in cast("list[object]", schema["items"])]
        for key in ("items", "additionalProperties", "additionalItems", "propertyNames", "not"):
            if isinstance(schema.get(key), dict):
                schema[key] = self.walk(schema[key])
        for rule_id, rule in self.local_rules:
            if rule_id not in self.disabled:
                schema = rule(schema)
        if not self.approximate and _single_pattern(schema) in MATCH_ALL_APPROXIMATE:
            self.declined.add("anchored-match-all-pattern-properties")
        return schema

    @property
    def local_rules(self) -> list[tuple[str, Callable[[Schema], Schema]]]:
        """The rules on one subschema, in the order they are applied."""
        return [
            ("drop-discriminator", self.drop_discriminator),
            ("drop-unrecognised-format", self.drop_unrecognised_format),
            ("draft7-tuple", self.draft7_tuple),
            ("match-all-pattern-properties", self.match_all_pattern_properties),
            ("anchored-match-all-pattern-properties", self.anchored_match_all),
            ("empty-additional-properties", self.empty_additional_properties),
            ("explicit-open-object", self.explicit_open_object),
            ("allof-single", self.allof_single),
            ("allof-merge-objects", self.allof_merge_objects),
            ("flatten-union", self.flatten_union),
            ("const-union-to-enum", self.const_union_to_enum),
            ("nullable-type-array", self.nullable_type_array),
            ("oneof-to-anyof", self.oneof_to_anyof),
            ("const-within-enum", self.const_within_enum),
            ("single-enum-to-const", self.single_enum_to_const),
        ]

    def drop_discriminator(self, schema: Schema) -> Schema:
        if "discriminator" in schema:
            del schema["discriminator"]
            self.fired.add("drop-discriminator")
        return schema

    def drop_unrecognised_format(self, schema: Schema) -> Schema:
        if isinstance(schema.get("format"), str) and schema["format"] not in FORMATS:
            del schema["format"]
            self.fired.add("drop-unrecognised-format")
        return schema

    def draft7_tuple(self, schema: Schema) -> Schema:
        items = schema.get("items")
        if not isinstance(items, list):
            return schema
        rest = schema.pop("additionalItems", None)
        out = {k: v for k, v in schema.items() if k != "items"}
        out["prefixItems"] = items
        if rest is not None:
            out["items"] = rest
        self.fired.add("draft7-tuple")
        return out

    def match_all_pattern_properties(self, schema: Schema) -> Schema:
        return self.pattern_map(schema, MATCH_ALL_EXACT, "match-all-pattern-properties")

    def anchored_match_all(self, schema: Schema) -> Schema:
        rule = "anchored-match-all-pattern-properties"
        return self.pattern_map(schema, MATCH_ALL_APPROXIMATE, rule)

    def pattern_map(self, schema: Schema, patterns: frozenset[str], rule: str) -> Schema:
        pattern = _single_pattern(schema)
        if pattern is None or pattern not in patterns:
            return schema
        value = cast("Schema", schema["patternProperties"])[pattern]
        out = {k: v for k, v in schema.items() if k != "patternProperties"}
        out["additionalProperties"] = value
        self.fired.add(rule)
        return out

    def empty_additional_properties(self, schema: Schema) -> Schema:
        extra = schema.get("additionalProperties")
        extra_schema = as_schema(extra)
        if (
            extra_schema is not None
            and _is_annotation_only(extra_schema)
            and ("properties" in schema or "required" in schema)
        ):
            schema["additionalProperties"] = True
            self.fired.add("empty-additional-properties")
        return schema

    def explicit_open_object(self, schema: Schema) -> Schema:
        types = declared_types(schema) or []
        if (
            "object" in types
            and "additionalProperties" not in schema
            and "patternProperties" not in schema
        ):
            schema["additionalProperties"] = True
            self.fired.add("explicit-open-object")
        return schema

    def allof_single(self, schema: Schema) -> Schema:
        members = schema.get("allOf")
        if not isinstance(members, list) or len(cast("list[object]", members)) != 1:
            return schema
        member = cast("list[object]", members)[0]
        rest = {k: v for k, v in schema.items() if k != "allOf"}
        if not isinstance(member, dict) or not _is_annotation_only(rest):
            return schema
        merged = {**cast("Schema", member), **rest}
        self.fired.add("allof-single")
        return merged

    def allof_merge_objects(self, schema: Schema) -> Schema:
        members = schema.get("allOf")
        rest = {k: v for k, v in schema.items() if k != "allOf"}
        if not isinstance(members, list) or not _is_annotation_only(rest):
            return schema
        resolved = [deref(self.root, m) for m in cast("list[object]", members)]
        objects: list[Schema] = []
        for member in resolved:
            if not isinstance(member, dict):
                return schema
            body = cast("Schema", member)
            allowed = {"type", "properties", "required", "additionalProperties"} | ANNOTATIONS
            if (
                declared_types(body) != ["object"]
                or body.get("additionalProperties", True) is not True
                or any(k not in allowed for k in body)
            ):
                return schema
            objects.append(body)
        properties: Schema = {}
        required: list[str] = []
        for body in objects:
            for name, value in cast("Schema", body.get("properties", {})).items():
                if name in properties and not json_equal(properties[name], value):
                    return schema
                properties[name] = value
            for name in cast("list[str]", body.get("required", [])):
                if name not in required:
                    required.append(name)
        merged: Schema = {**rest, "type": "object", "properties": properties}
        if required:
            merged["required"] = required
        merged["additionalProperties"] = True
        self.fired.add("allof-merge-objects")
        return merged

    def flatten_union(self, schema: Schema) -> Schema:
        branches = schema.get("anyOf")
        if not isinstance(branches, list):
            return schema
        flat: list[object] = []
        changed = False
        for branch in cast("list[object]", branches):
            body = as_schema(branch)
            if body is not None and set(body) == {"anyOf"}:
                flat.extend(as_list(body["anyOf"]) or [])
                changed = True
            else:
                flat.append(branch)
        if changed:
            schema["anyOf"] = flat
            self.fired.add("flatten-union")
        return schema

    def const_union_to_enum(self, schema: Schema) -> Schema:
        for key in ("anyOf", "oneOf"):
            branches = schema.get(key)
            if not isinstance(branches, list):
                continue
            admitted: list[list[object]] = []
            types: set[str] = set()
            for branch in cast("list[object]", branches):
                body = as_schema(branch)
                if body is None or any(
                    k not in ANNOTATIONS | {"const", "enum", "type"} for k in body
                ):
                    return schema
                values = _admitted(body)
                if values is None:
                    return schema
                admitted.append(values)
                types.add(cast("str", body["type"]) if isinstance(body.get("type"), str) else "*")
            rest = {k: v for k, v in schema.items() if k != key}
            if not _is_annotation_only(rest):
                return schema
            # anyOf admits a value one branch admits; oneOf, a value exactly one admits.
            unique = _distinct([v for values in admitted for v in values])
            if key == "oneOf":
                unique = [
                    v for v in unique if sum(_contains(values, v) for values in admitted) == 1
                ]
            if not unique:
                return schema  # no value at all: nothing in the profile says so
            out: Schema = dict(rest)
            if len(types) == 1 and "*" not in types:
                out["type"] = types.pop()
            out["enum"] = unique
            self.fired.add("const-union-to-enum")
            return out
        return schema

    def const_within_enum(self, schema: Schema) -> Schema:
        values = as_list(schema.get("enum"))
        if "const" in schema and values is not None and _contains(values, schema["const"]):
            out = {k: v for k, v in schema.items() if k != "enum"}
            self.fired.add("const-within-enum")
            return out
        return schema

    def nullable_type_array(self, schema: Schema) -> Schema:
        branches = schema.get("anyOf")
        if not isinstance(branches, list) or len(cast("list[object]", branches)) != 2:
            return schema
        rest = {k: v for k, v in schema.items() if k != "anyOf"}
        if not _is_annotation_only(rest):
            return schema
        pair = cast("list[object]", branches)
        nulls = [b for b in pair if json_equal(b, {"type": "null"})]
        others = [b for b in pair if not any(b is n for n in nulls)]
        if len(nulls) != 1 or len(others) != 1 or not isinstance(others[0], dict):
            return schema
        other = dict(cast("Schema", others[0]))
        if not isinstance(other.get("type"), str) or other["type"] == "null":
            return schema
        other["type"] = [other["type"], "null"]
        if "const" in other:
            other["enum"] = [other.pop("const"), None]
        elif isinstance(other.get("enum"), list):
            other["enum"] = [*cast("list[object]", other["enum"]), None]
        self.fired.add("nullable-type-array")
        return {**other, **rest}

    def oneof_to_anyof(self, schema: Schema) -> Schema:
        branches = schema.get("oneOf")
        if (
            isinstance(branches, list)
            and "anyOf" not in schema
            and len(cast("list[object]", branches)) >= 2
            and union_problem(self.root, cast("list[object]", branches)) is None
        ):
            out = {("anyOf" if k == "oneOf" else k): v for k, v in schema.items()}
            self.fired.add("oneof-to-anyof")
            return out
        return schema

    def single_enum_to_const(self, schema: Schema) -> Schema:
        values = schema.get("enum")
        if (
            isinstance(values, list)
            and len(cast("list[object]", values)) == 1
            and "const" not in schema
        ):
            out = {k: v for k, v in schema.items() if k != "enum"}
            out["const"] = cast("list[object]", values)[0]
            self.fired.add("single-enum-to-const")
            return out
        return schema


def _single_pattern(schema: Schema) -> str | None:
    """The one pattern of patternProperties when nothing else constrains the members."""
    patterns = as_schema(schema.get("patternProperties"))
    if (
        patterns is None
        or len(patterns) != 1
        or "properties" in schema
        or "additionalProperties" in schema
    ):
        return None
    return next(iter(patterns))


def _contains(values: list[object], value: object) -> bool:
    """Whether a list holds the value, compared as JSON (true is not 1; 1 is 1.0)."""
    return any(json_equal(value, v) for v in values)


def _distinct(values: list[object]) -> list[object]:
    out: list[object] = []
    for value in values:
        if not _contains(out, value):
            out.append(value)
    return out


def _admitted(body: Schema) -> list[object] | None:
    """The values a literal schema admits: its const and enum together, of its type; None
    when it is not a literal or its type cannot be read."""
    candidates: list[object] | None = None
    if "const" in body:
        candidates = [body["const"]]
    if "enum" in body:
        listed = as_list(body["enum"])
        if listed is None:
            return None
        candidates = (
            listed if candidates is None else [v for v in candidates if _contains(listed, v)]
        )
    if candidates is None:
        return None
    if "type" in body:
        declared = declared_types(body)
        if declared is None:
            return None
        candidates = [v for v in candidates if value_types(v) & set(declared)]
    return _distinct(candidates)


def normalise_in_full(
    schema: object, disabled: frozenset[str] = frozenset(), *, approximate: bool = False
) -> Normalised:
    """The schema rewritten into the profile as far as the rules allow, the rules used, and
    why constructs an approximate rule would rewrite were left as they are.

    `disabled` names rules not to apply; the corpus report uses it to find which rule
    removes which construct. The approximate rules apply only with `approximate`.
    """
    return _Normaliser(schema, disabled, approximate=approximate).run()


def normalise(
    schema: object, disabled: frozenset[str] = frozenset(), *, approximate: bool = False
) -> tuple[object, list[str]]:
    """The schema rewritten into the profile as far as the rules allow, and the rules used."""
    result = normalise_in_full(schema, disabled, approximate=approximate)
    return result.schema, result.fired


def main(argv: list[str]) -> int:
    approximate = "--approximate" in argv[1:]
    paths = [a for a in argv[1:] if a != "--approximate"]
    result = normalise_in_full(load_json(Path(paths[0])), approximate=approximate)
    sys.stdout.write(dumps(result.schema))
    sys.stderr.write(f"rules: {', '.join(result.fired) or 'none'}\n")
    for reason in result.declined:
        sys.stderr.write(f"not rewritten: {reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
