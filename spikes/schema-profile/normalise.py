"""Mechanical rewrites of what emitters produce into the profile.

`normalise(schema)` returns the rewritten schema and the identifiers of the rules that
fired. Every rule is a rewrite whose result accepts the same instances as its input —
under the reading of JSON Schema the emitter meant (draft 7 for `items` as a list) — with
the one exception marked approximate in `RULES`. A construct for which no such rewrite
exists is left as it is, so that the profile check rejects it; `REJECTIONS` says why each
of the constructs emitters were seen to produce cannot be rewritten.

Usage: python normalise.py SCHEMA.json   (prints the normalised schema)
"""

from __future__ import annotations

import copy
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import cast

from canonical import dumps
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
    union_problem,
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
        "patternProperties with one pattern that matches every key, and nothing else, "
        "becomes additionalProperties: <schema> (a map).",
        exact=False,
        caveat="For the pattern ^.*$ only: '.' does not match a line terminator, so a key "
        "that contains one was unconstrained before and must match the value schema after.",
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
    "const-union-to-enum": Rule("A union whose branches are all literals becomes one enum."),
    "single-enum-to-const": Rule("enum with one value becomes const."),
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


def _is_annotation_only(schema: Schema) -> bool:
    """Only annotations, and the keywords of the root, which do not constrain the value."""
    return all(key in ANNOTATIONS | ROOT_ONLY for key in schema)


class _Normaliser:
    def __init__(self, schema: object, disabled: frozenset[str]) -> None:
        self.root: object = copy.deepcopy(schema)
        self.fired: set[str] = set()
        self.disabled = disabled

    def run(self) -> tuple[object, list[str]]:
        if as_schema(self.root) is None:
            return self.root, []
        for _ in range(20):
            before = json.dumps(self.root, sort_keys=True, default=str)
            self.root_rules()
            self.root = self.walk(self.root)
            if json.dumps(self.root, sort_keys=True, default=str) == before:
                break
        return self.root, sorted(self.fired)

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
        return schema

    @property
    def local_rules(self) -> list[tuple[str, Callable[[Schema], Schema]]]:
        """The rules on one subschema, in the order they are applied."""
        return [
            ("drop-discriminator", self.drop_discriminator),
            ("drop-unrecognised-format", self.drop_unrecognised_format),
            ("draft7-tuple", self.draft7_tuple),
            ("match-all-pattern-properties", self.match_all_pattern_properties),
            ("empty-additional-properties", self.empty_additional_properties),
            ("explicit-open-object", self.explicit_open_object),
            ("allof-single", self.allof_single),
            ("allof-merge-objects", self.allof_merge_objects),
            ("flatten-union", self.flatten_union),
            ("const-union-to-enum", self.const_union_to_enum),
            ("nullable-type-array", self.nullable_type_array),
            ("oneof-to-anyof", self.oneof_to_anyof),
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
        patterns = schema.get("patternProperties")
        if (
            not isinstance(patterns, dict)
            or len(cast("Schema", patterns)) != 1
            or "properties" in schema
            or "additionalProperties" in schema
        ):
            return schema
        ((pattern, value),) = cast("Schema", patterns).items()
        if pattern not in MATCH_ALL_EXACT | MATCH_ALL_APPROXIMATE:
            return schema
        out = {k: v for k, v in schema.items() if k != "patternProperties"}
        out["additionalProperties"] = value
        self.fired.add("match-all-pattern-properties")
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
                if name in properties and properties[name] != value:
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
            values: list[object] = []
            types: set[str] = set()
            for branch in cast("list[object]", branches):
                if not isinstance(branch, dict):
                    return schema
                body = cast("Schema", branch)
                if any(k not in ANNOTATIONS | {"const", "enum", "type"} for k in body):
                    return schema
                if "const" in body:
                    values.append(body["const"])
                elif isinstance(body.get("enum"), list):
                    values.extend(cast("list[object]", body["enum"]))
                else:
                    return schema
                if isinstance(body.get("type"), str):
                    types.add(cast("str", body["type"]))
                else:
                    types.add("*")
            rest = {k: v for k, v in schema.items() if k != key}
            if not _is_annotation_only(rest):
                return schema
            unique: list[object] = []
            for value in values:
                if not any(_same(value, seen) for seen in unique):
                    unique.append(value)
            out: Schema = dict(rest)
            if len(types) == 1 and "*" not in types:
                out["type"] = types.pop()
            out["enum"] = unique
            self.fired.add("const-union-to-enum")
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
        nulls = [b for b in pair if as_schema(b) == {"type": "null"}]
        others = [b for b in pair if b not in nulls]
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
        if isinstance(values, list) and len(cast("list[object]", values)) == 1:
            out = {k: v for k, v in schema.items() if k != "enum"}
            out["const"] = cast("list[object]", values)[0]
            self.fired.add("single-enum-to-const")
            return out
        return schema


def _same(a: object, b: object) -> bool:
    numeric = (int, float, Decimal)
    if isinstance(a, numeric) and isinstance(b, numeric):
        if isinstance(a, bool) or isinstance(b, bool):
            return a is b
        return Decimal(str(a)) == Decimal(str(b))
    return type(a) is type(b) and a == b


def normalise(schema: object, disabled: frozenset[str] = frozenset()) -> tuple[object, list[str]]:
    """The schema rewritten into the profile as far as the rules allow, and the rules used.

    `disabled` names rules not to apply; the corpus report uses it to find which rule
    removes which construct.
    """
    return _Normaliser(schema, disabled).run()


def main(argv: list[str]) -> int:
    schema = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    result, fired = normalise(schema)
    sys.stdout.write(dumps(result))
    sys.stderr.write(f"rules: {', '.join(fired) or 'none'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
