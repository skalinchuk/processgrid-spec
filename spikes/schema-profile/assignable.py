"""Assignability of profile schemas: is every instance of `source` valid against `target`?

`is_assignable(source, target)` takes two profile schemas (after normalisation), each the
root of its own document, and returns a `Verdict`. When the verdict is false it names the
place in each schema where inclusion fails, as JSON pointers, and the reason; for a
pattern it also gives a string that the source accepts and the target rejects.

The answer is sound: true only if every instance of the source is valid against the
target. It is conservative in the cases listed in `assignability.md`: there it answers
false although the inclusion holds. See that file for the algorithm and its complexity.

Usage: python assignable.py SOURCE.json TARGET.json
"""

from __future__ import annotations

import math
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, cast

import automata
from canonical import compact, load_json
from instances import TooDeepError, exact_decimal, is_integer, valid
from profile_lint import (
    Schema,
    as_list,
    as_schema,
    declared_types,
    escape,
    exact,
    is_number,
    json_equal,
    resolve_local,
)

ALL_TYPES = ("null", "boolean", "string", "integer", "number", "array", "object")
MAX_ENUMERATION = 1000


@dataclass(frozen=True)
class Verdict:
    assignable: bool
    source_pointer: str = ""
    target_pointer: str = ""
    reason: str = ""
    witness: object = field(default=None, compare=False)

    def __bool__(self) -> bool:
        return self.assignable

    def __str__(self) -> str:
        if self.assignable:
            return "assignable"
        return (
            f"not assignable: source #{self.source_pointer}, target #{self.target_pointer}: "
            f"{self.reason}"
        )


YES = Verdict(True)


@dataclass(frozen=True)
class Node:
    """A schema together with its document and its location in that document."""

    schema: Schema
    root: object
    pointer: str
    # A source narrowed by the checker (one value of a discriminator) has its own identity.
    variant: str = ""

    def child(self, schema: object, *tokens: str | int) -> Node:
        pointer = self.pointer + "".join(f"/{escape(str(t))}" for t in tokens)
        return Node(cast("Schema", schema), self.root, pointer)

    @property
    def key(self) -> str:
        return f"{self.pointer}|{self.variant}"


def _no(source: Node, target: Node, reason: str, witness: object = None) -> Verdict:
    return Verdict(False, source.pointer, target.pointer, reason, witness)


class UndecidedError(Exception):
    """The check cannot go on: a reference does not resolve, references form a cycle that
    reaches no schema, or a resource limit was hit. The verdict is then false, never true."""

    def __init__(self, reason: str, pointer: str = "", *, in_source: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.pointer = pointer
        self.in_source = in_source


def resolve(node: Node, *, in_source: bool = False) -> tuple[Node, bool]:
    """Follow `$ref` to the schema it finally names; return it and whether a reference was
    followed. A chain of references of any length ends at its last definition; a reference
    that does not resolve, or a cycle of references that never reaches a schema, raises
    `UndecidedError`."""
    seen: set[str] = set()
    followed = False
    while True:
        ref = node.schema.get("$ref")
        if not isinstance(ref, str):
            return node, followed
        if ref in seen:
            msg = f"the reference {ref!r} is part of a cycle of references that names no schema"
            raise UndecidedError(msg, node.pointer, in_source=in_source)
        seen.add(ref)
        target = as_schema(resolve_local(node.root, ref))
        if target is None:
            msg = f"the reference {ref!r} does not resolve to a schema"
            raise UndecidedError(msg, node.pointer, in_source=in_source)
        node = Node(target, node.root, ref[1:])
        followed = True


class _Checker:
    def __init__(self) -> None:
        # Pairs of definitions assumed to be included while their check is in progress:
        # the greatest fixed point, which is the meaning of recursive types.
        self.assumed: set[tuple[str, str, str]] = set()

    # --- dispatch -------------------------------------------------------------------------

    def check(self, source: Node, target: Node) -> Verdict:
        target, t_ref = self.follow(target)
        source, s_ref = self.follow(source, in_source=True)
        if (t_ref or s_ref) and self.assume(source, target, ""):
            return YES
        if _is_anything(target.schema):
            return YES
        for key in ("anyOf", "oneOf"):
            branches = as_list(source.schema.get(key))
            if branches is not None:
                for index, branch in enumerate(branches):
                    verdict = self.check(source.child(branch, key, index), target)
                    if not verdict:
                        return verdict
                return YES
        values = literal_values(source.schema)
        if values is not None:
            return self.values(source, target, values)
        if _is_anything(source.schema):
            return _no(source, target, "the source accepts every value; the target does not")
        types = declared_types(source.schema)
        if not types:
            # Not a schema of the profile: no type to compare, which must not pass as true.
            return _no(source, target, "the source declares no type that can be compared")
        for name in types:
            verdict = self.typed(source, name, target)
            if not verdict:
                return verdict
        return YES

    def assume(self, source: Node, target: Node, name: str) -> bool:
        """True if the pair is already assumed; otherwise assume it from now on."""
        key = (source.key, target.key, name)
        if key in self.assumed:
            return True
        self.assumed.add(key)
        return False

    def follow(self, node: Node, *, in_source: bool = False) -> tuple[Node, bool]:
        return resolve(node, in_source=in_source)

    def values(self, source: Node, target: Node, values: list[object]) -> Verdict:
        """A finite source: every value it allows must be valid against the target."""
        for value in values:
            if valid(value, source.schema, source.root) and not valid(
                value, target.schema, target.root
            ):
                return _no(
                    source,
                    target,
                    f"the value {compact(value)} is not valid against the target",
                    value,
                )
        return YES

    # --- one JSON type of the source --------------------------------------------------------

    def typed(self, source: Node, name: str, target: Node) -> Verdict:
        """The instances of the source that have the JSON type `name`."""
        target, followed = self.follow(target)
        if followed and self.assume(source, target, name):
            return YES
        if _is_anything(target.schema):
            return YES
        for key in ("anyOf", "oneOf"):
            branches = as_list(target.schema.get(key))
            if branches is not None:
                return self.into_union(source, name, target, key, branches)
        finite = finite_values(source.schema, name)
        if finite is not None:
            return self.values(source, target, finite)
        target_values = literal_values(target.schema)
        if target_values is not None and name in ("integer", "number"):
            return self.numbers(
                source, target, integer=name == "integer" or _integral(source.schema)
            )
        if target_values is not None:
            return _no(
                source,
                target,
                f"the target allows only {len(target_values)} values; "
                f"the source allows more {name} values",
            )
        target_types = declared_types(target.schema) or []
        if name in target_types or (name == "integer" and "number" in target_types):
            return self.facets(source, name, target)
        if name == "number" and "integer" in target_types:
            if _integral(source.schema):
                return self.facets(source, "integer", target)
            return _no(source, target, "the source allows numbers that are not integers")
        allowed = ", ".join(target_types) or "no type"
        return _no(source, target, f"the source allows {name} values; the target allows {allowed}")

    def into_union(
        self, source: Node, name: str, target: Node, key: str, branches: list[object]
    ) -> Verdict:
        """Pick the branch of a target union that an instance of the source would select."""
        members = [target.child(b, key, i) for i, b in enumerate(branches)]
        resolved = [self.follow(m)[0] for m in members]
        kinds = [_type_set(m) for m in resolved]
        wanted = {"integer", "number"} if name == "number" else {name}
        candidates = [m for m, k in zip(members, kinds, strict=True) if k & wanted]
        if not candidates:
            return _no(source, target, f"no branch of the target allows {name} values")
        if name != "object" or len(candidates) == 1:
            if len(candidates) == 1:
                return self.typed(source, name, candidates[0])
            # integers in one branch and other numbers in another
            if not _integral(source.schema):
                return _no(
                    source,
                    target,
                    "the source's numbers are split between two "
                    "branches of the target; this is not decided",
                )
            integer_branch = next(m for m, k in zip(members, kinds, strict=True) if "integer" in k)
            return self.typed(source, "integer", integer_branch)
        return self.into_discriminated(source, target, candidates)

    def into_discriminated(self, source: Node, target: Node, branches: list[Node]) -> Verdict:
        resolved = [self.follow(b)[0] for b in branches]
        tag = _discriminator(resolved)
        if tag is None:
            return _no(source, target, "the target's object branches have no discriminator")
        # A list, not a dict: true and 1 are different tags but equal Python keys.
        tags = [(_const_of(b, tag), b) for b in branches]
        properties = as_schema(source.schema.get("properties")) or {}
        required = as_list(source.schema.get("required")) or []
        if tag not in required:
            return _no(source, target, f"the source does not require the discriminator {tag!r}")
        member = Node(
            cast("Schema", properties.get(tag, {})),
            source.root,
            source.pointer + f"/properties/{escape(tag)}",
        )
        member = self.follow(member, in_source=True)[0]
        values = literal_values(member.schema)
        if values is None:
            return _no(
                source, target, f"the source does not fix the discriminator {tag!r} to known values"
            )
        for value in values:
            branch = next((b for t, b in tags if json_equal(t, value)), None)
            if branch is None:
                return _no(source, target, f"no branch of the target has {tag} = {value!r}")
            narrowed = dict(source.schema)
            narrowed["properties"] = {**properties, tag: {"const": value}}
            variant = f"{source.variant}{tag}={value!r};"
            verdict = self.typed(
                Node(narrowed, source.root, source.pointer, variant), "object", branch
            )
            if not verdict:
                return verdict
        return YES

    # --- facets of one type ---------------------------------------------------------------

    def facets(self, source: Node, name: str, target: Node) -> Verdict:
        if name in ("null", "boolean"):
            return YES
        if name == "string":
            return self.strings(source, target)
        if name in ("integer", "number"):
            return self.numbers(source, target, integer=name == "integer")
        if name == "array":
            return self.arrays(source, target)
        return self.objects(source, target)

    def strings(self, source: Node, target: Node) -> Verdict:
        s, t = source.schema, target.schema
        if "format" in t and s.get("format") != t["format"]:
            return _no(
                source,
                target,
                f"the target requires format {t['format']!r}"
                + (f"; the source has {s['format']!r}" if "format" in s else ""),
            )
        left = automata.StringLanguage(s.get("pattern"), s.get("minLength", 0), s.get("maxLength"))
        right = automata.StringLanguage(t.get("pattern"), t.get("minLength", 0), t.get("maxLength"))
        if left.pattern is None and right.pattern is None:
            if left.min_length < right.min_length or (
                right.max_length is not None
                and (left.max_length is None or left.max_length > right.max_length)
            ):
                return _no(source, target, "the source allows lengths the target does not")
            return YES
        try:
            result = automata.included(left, right)
        except automata.TooComplexError:
            return _no(source, target, "the patterns are too complex to compare")
        if result.holds:
            return YES
        reason = f"the source allows {result.counterexample!r}, which the target rejects"
        if "format" in s:
            reason += " (the source's format may exclude it; this is not decided)"
        return _no(source, target, reason, result.counterexample)

    def numbers(self, source: Node, target: Node, *, integer: bool) -> Verdict:
        s, t = source.schema, target.schema
        low, low_open = _bound(s, lower=True)
        high, high_open = _bound(s, lower=False)
        step = exact(s["multipleOf"]) if "multipleOf" in s else None
        if integer:
            step = _lcm(step, Fraction(1)) if step is not None else Fraction(1)
        points: list[Fraction] | None = None
        if step is not None:
            first = _first_multiple(low, low_open, step, up=True)
            last = _first_multiple(high, high_open, step, up=False)
            if first is not None and last is not None:
                if first > last:
                    return YES  # the source has no number
                count = int((last - first) / step) + 1
                if count <= MAX_ENUMERATION:
                    points = [first + k * step for k in range(count)]
            low, low_open = (first, False) if first is not None else (None, False)
            high, high_open = (last, False) if last is not None else (None, False)
        elif low is not None and high is not None:
            if low > high or (low == high and (low_open or high_open)):
                return YES  # the source has no number
            if low == high:
                points = [low]
        if points is not None:
            for point in points:
                value = _json_number(point)
                if not valid(value, t, target.root):
                    return _no(
                        source,
                        target,
                        f"the source allows {value}, which the target rejects",
                        value,
                    )
            return YES
        if literal_values(t) is not None:
            return _no(
                source,
                target,
                f"the target allows only {len(literal_values(t) or [])} values; "
                "the source allows more",
            )
        t_low, t_low_open = _bound(t, lower=True)
        t_high, t_high_open = _bound(t, lower=False)
        if t_low is not None and (
            low is None or low < t_low or (low == t_low and t_low_open and not low_open)
        ):
            return _no(source, target, "the source allows numbers below the target's lower bound")
        if t_high is not None and (
            high is None or high > t_high or (high == t_high and t_high_open and not high_open)
        ):
            return _no(source, target, "the source allows numbers above the target's upper bound")
        target_step = exact(t["multipleOf"]) if "multipleOf" in t else None
        if (
            declared_types(t) == ["integer"]
            or declared_types(t) == ["integer", "null"]
            or (declared_types(t) == ["null", "integer"])
        ):
            target_step = _lcm(target_step, Fraction(1)) if target_step is not None else Fraction(1)
        if target_step is not None:
            if step is None:
                return _no(
                    source,
                    target,
                    "the source allows numbers that are not multiples of "
                    f"{_json_number(target_step)}",
                )
            anchor = low if low is not None else (high if high is not None else Fraction(0))
            if (step / target_step).denominator != 1 or (anchor / target_step).denominator != 1:
                return _no(
                    source,
                    target,
                    f"multiples of {_json_number(step)} are not all multiples of "
                    f"{_json_number(target_step)}",
                )
        return YES

    def arrays(self, source: Node, target: Node) -> Verdict:
        s, t = source.schema, target.schema
        s_prefix, t_prefix = (
            as_list(s.get("prefixItems")) or [],
            as_list(t.get("prefixItems")) or [],
        )
        s_rest, t_rest = s.get("items", {}), t.get("items", {})
        s_low, t_low = cast("int", s.get("minItems", 0)), cast("int", t.get("minItems", 0))
        s_high = _max_length(s, s_prefix, s_rest)
        t_high = _max_length(t, t_prefix, t_rest)
        if s_high is not None and s_low > s_high:
            return YES  # the source has no array
        if s_low < t_low:
            return _no(
                source,
                target,
                f"the source allows arrays of {s_low} items; the target needs at least {t_low}",
            )
        if t_high is not None and (s_high is None or s_high > t_high):
            return _no(source, target, f"the source allows more than {t_high} items")
        positions = max(len(s_prefix), len(t_prefix)) + 1
        for index in range(positions):
            if s_high is not None and index >= s_high:
                break
            s_item, s_where = _position(s_prefix, s_rest, index, present="items" in s)
            t_item, t_where = _position(t_prefix, t_rest, index, present="items" in t)
            if s_item is False:
                break
            if t_item is False:  # excluded by the length check
                continue
            verdict = self.check(source.child(s_item, *s_where), target.child(t_item, *t_where))
            if not verdict:
                return verdict
        if t.get("uniqueItems") and not s.get("uniqueItems") and (s_high is None or s_high > 1):
            return _no(source, target, "the target requires unique items; the source does not")
        return YES

    def objects(self, source: Node, target: Node) -> Verdict:
        s, t = source.schema, target.schema
        s_map, t_map = (
            isinstance(s.get("additionalProperties"), dict),
            isinstance(t.get("additionalProperties"), dict),
        )
        if s_map:
            return self.map_into(source, target, t_map=t_map)
        s_props = as_schema(s.get("properties")) or {}
        s_required = set(cast("list[str]", as_list(s.get("required")) or []))
        s_open = s.get("additionalProperties", True) is True
        if t_map:
            return self.record_into_map(source, target, s_props, s_open=s_open)
        t_props = as_schema(t.get("properties")) or {}
        t_required = cast("list[str]", as_list(t.get("required")) or [])
        t_open = t.get("additionalProperties", True) is True
        for name in t_required:
            if name not in s_required:
                where = "optional in" if name in s_props else "not declared by"
                return _no(
                    source, target, f"the target requires {name!r}, which is {where} the source"
                )
        for name, schema in s_props.items():
            if name in t_props:
                verdict = self.check(
                    source.child(schema, "properties", name),
                    target.child(t_props[name], "properties", name),
                )
                if not verdict:
                    return verdict
            elif not t_open:
                return _no(
                    source.child(schema, "properties", name),
                    target,
                    f"the source may have {name!r}; the target is closed",
                )
        if s_open:
            if not t_open:
                return _no(source, target, "the source is open; the target is closed")
            for name, schema in t_props.items():
                if name not in s_props and not _is_anything(cast("Schema", schema)):
                    return _no(
                        source,
                        target.child(schema, "properties", name),
                        f"the open source may have {name!r} with any value",
                    )
        return YES

    def record_into_map(
        self, source: Node, target: Node, s_props: Schema, *, s_open: bool
    ) -> Verdict:
        t = target.schema
        keys = as_schema(t.get("propertyNames")) or {}
        value = target.child(t["additionalProperties"], "additionalProperties")
        for name, schema in s_props.items():
            if not valid(name, {"type": "string", **keys}, target.root):
                return _no(source, target, f"the key {name!r} is not allowed by the target")
            verdict = self.check(source.child(schema, "properties", name), value)
            if not verdict:
                return verdict
        if s_open and not (_is_anything(value.schema) and _all_strings(keys)):
            return _no(source, target, "the source is open; the target constrains every member")
        return YES

    def map_into(self, source: Node, target: Node, *, t_map: bool) -> Verdict:
        s, t = source.schema, target.schema
        s_keys = as_schema(s.get("propertyNames")) or {}
        s_value = source.child(s["additionalProperties"], "additionalProperties")
        if t_map:
            t_keys = as_schema(t.get("propertyNames")) or {}
            s_where = ("propertyNames",) if "propertyNames" in s else ()
            t_where = ("propertyNames",) if "propertyNames" in t else ()
            keys = self.strings(
                source.child({"type": "string", **s_keys}, *s_where),
                target.child({"type": "string", **t_keys}, *t_where),
            )
            if not keys:
                return Verdict(
                    False,
                    keys.source_pointer,
                    keys.target_pointer,
                    f"keys: {keys.reason}",
                    keys.witness,
                )
            return self.check(
                s_value, target.child(t["additionalProperties"], "additionalProperties")
            )
        if as_list(t.get("required")):
            return _no(source, target, "the target requires members; the source allows {}")
        if t.get("additionalProperties", True) is not True:
            return _no(
                source,
                target,
                "the source is a map; the target is a closed record "
                "(a map with finitely many keys is not decided)",
            )
        for name, schema in (as_schema(t.get("properties")) or {}).items():
            if valid(name, {"type": "string", **s_keys}, source.root):
                verdict = self.check(s_value, target.child(schema, "properties", name))
                if not verdict:
                    return verdict
        return YES


# --- helpers ------------------------------------------------------------------------------


def _is_anything(schema: Schema) -> bool:
    keywords = {"type", "$ref", "anyOf", "oneOf", "const", "enum"}
    return not any(k in schema for k in keywords)


def literal_values(schema: Schema) -> list[object] | None:
    """The values `const` and `enum` allow together (compared as JSON), or None."""
    listed = as_list(schema.get("enum"))
    if "const" in schema:
        const: object = schema["const"]
        if listed is not None and not any(json_equal(const, v) for v in listed):
            return []
        return [const]
    return listed


def finite_values(schema: Schema, name: str) -> list[object] | None:
    """All instances of type `name`, when there are few enough to list."""
    if name == "null":
        return [None]
    if name == "boolean":
        return [False, True]
    if (name in ("integer", "number") and _integral(schema)) or name == "integer":
        low, low_open = _bound(schema, lower=True)
        high, high_open = _bound(schema, lower=False)
        if low is None or high is None:
            return None
        step = exact(schema["multipleOf"]) if "multipleOf" in schema else Fraction(1)
        step = _lcm(step, Fraction(1))
        first = _first_multiple(low, low_open, step, up=True)
        last = _first_multiple(high, high_open, step, up=False)
        if first is None or last is None:
            return None
        count = int((last - first) / step) + 1
        if count > MAX_ENUMERATION:
            return None
        return [int(first + k * step) for k in range(max(count, 0))]
    if name == "string" and schema.get("maxLength") == 0:
        return [""]
    return None


def _integral(schema: Schema) -> bool:
    """Whether every number the schema allows is an integer."""
    if "multipleOf" in schema and exact(schema["multipleOf"]).denominator == 1:
        return True
    return declared_types(schema) in (["integer"], ["integer", "null"], ["null", "integer"])


def _bound(schema: Schema, *, lower: bool) -> tuple[Fraction | None, bool]:
    inclusive, exclusive = (
        ("minimum", "exclusiveMinimum") if lower else ("maximum", "exclusiveMaximum")
    )
    bound: Fraction | None = None
    open_ = False
    if inclusive in schema:
        bound = exact(schema[inclusive])
    if exclusive in schema:
        value = exact(schema[exclusive])
        if bound is None or (value >= bound if lower else value <= bound):
            bound, open_ = value, True
    return bound, open_


def _lcm(a: Fraction, b: Fraction) -> Fraction:
    return Fraction(math.lcm(a.numerator, b.numerator), math.gcd(a.denominator, b.denominator))


def _first_multiple(
    bound: Fraction | None, open_: bool, step: Fraction, *, up: bool
) -> Fraction | None:
    """The first multiple of `step` inside the bound, moving inwards; None if unbounded."""
    if bound is None:
        return None
    k = math.ceil(bound / step) if up else math.floor(bound / step)
    if open_ and k * step == bound:
        k += 1 if up else -1
    return k * step


def _max_length(schema: Schema, prefix: list[object], rest: object) -> int | None:
    high = cast("int | None", schema.get("maxItems"))
    if rest is False:
        return len(prefix) if high is None else min(high, len(prefix))
    return high


def _position(
    prefix: list[object], rest: object, index: int, *, present: bool
) -> tuple[object, tuple[str | int, ...]]:
    """The schema of the item at `index`, and where it is (the array itself when `items`
    is left out and every further item is allowed)."""
    if index < len(prefix):
        return prefix[index], ("prefixItems", index)
    return rest, ("items",) if present else ()


def _type_set(node: Node) -> set[str]:
    schema = node.schema
    if _is_anything(schema):
        return set(ALL_TYPES)
    for key in ("anyOf", "oneOf"):
        branches = as_list(schema.get(key))
        if branches is not None:
            out: set[str] = set()
            for i, b in enumerate(branches):
                out |= _type_set(resolve(node.child(b, key, i))[0])
            return out
    values = literal_values(schema)
    if values is not None:
        return {_kind(v) for v in values}
    types = set(declared_types(schema) or [])
    if "number" in types:
        types.add("integer")
    return types


def _kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if is_number(value):
        return "integer" if is_integer(value) else "number"
    return "array" if isinstance(value, list) else "object"


def _const_of(node: Node, tag: str) -> object:
    resolved = resolve(node)[0]
    props = as_schema(resolved.schema.get("properties")) or {}
    member = resolve(Node(cast("Schema", props[tag]), node.root, ""))[0]
    return member.schema["const"]


def _discriminator(branches: list[Node]) -> str | None:
    common: set[str] | None = None
    for branch in branches:
        names = set(cast("list[str]", as_list(branch.schema.get("required")) or []))
        common = names if common is None else common & names
    for tag in sorted(common or ()):
        try:
            values = [_const_of(b, tag) for b in branches]
        except KeyError:
            continue
        if all(not json_equal(a, b) for i, a in enumerate(values) for b in values[i + 1 :]):
            return tag
    return None


def _all_strings(keys: Schema) -> bool:
    return not any(k in keys for k in ("minLength", "maxLength", "pattern"))


def _json_number(value: Fraction) -> int | Decimal:
    """The JSON number with exactly this value, whatever its number of digits.

    Bounds and steps are decimals, so every point the check computes has a terminating
    decimal expansion; one that does not is not a JSON number and stops the check. No
    arithmetic of the `decimal` context is involved, so nothing is rounded."""
    if value.denominator == 1:
        return int(value)
    number = exact_decimal(value)
    if number is None:
        msg = f"{value} has no finite decimal expansion"
        raise UndecidedError(msg)
    return number


def is_assignable(source: object, target: object) -> Verdict:
    """Whether every instance valid against `source` is valid against `target`.

    When the check cannot be completed (see `UndecidedError`) the verdict is false and its
    reason says why: an interrupted check never answers true."""
    try:
        return _Checker().check(
            Node(cast("Schema", source), source, ""), Node(cast("Schema", target), target, "")
        )
    except UndecidedError as error:
        where = (error.pointer, "") if error.in_source else ("", error.pointer)
        return Verdict(False, *where, f"not decided: {error.reason}")
    except (RecursionError, TooDeepError):
        return Verdict(False, "", "", "not decided: the schemas are nested too deeply")


def iter_keywords(schema: object) -> Iterator[str]:
    """Every keyword used anywhere in a schema (for the coverage of the pair corpus)."""
    node = as_schema(schema)
    if node is None:
        return
    for key, value in node.items():
        yield key
        if key in ("properties", "$defs"):
            for child in (as_schema(value) or {}).values():
                yield from iter_keywords(child)
        elif key in ("anyOf", "oneOf", "prefixItems"):
            for child in as_list(value) or []:
                yield from iter_keywords(child)
        elif key in ("items", "additionalProperties", "propertyNames"):
            yield from iter_keywords(value)


def main(argv: list[str]) -> int:
    source: Any = load_json(Path(argv[1]))
    target: Any = load_json(Path(argv[2]))
    verdict = is_assignable(source, target)
    sys.stdout.write(f"{verdict}\n")
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
