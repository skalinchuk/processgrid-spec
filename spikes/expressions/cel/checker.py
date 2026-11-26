"""Static type checker of the restricted CEL profile.

The checker assigns a type to every subexpression from the types of the scopes alone. It reports
every mistake it finds as a diagnostic, and gives a subexpression that already has an error the
type `ERROR`, which absorbs further errors, so that one mistake gives one diagnostic.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from expressions.cel import celtypes as t
from expressions.cel.celtypes import Type
from expressions.cel.nodes import (
    Binary,
    Call,
    Coalesce,
    Cond,
    Ident,
    Index,
    ListLit,
    Literal,
    MapLit,
    Node,
    Select,
    Unary,
    path_of,
)
from expressions.cel.values import Duration, Timestamp, ValueRangeError
from expressions.common.diagnostics import (
    MISSING,
    Diagnostic,
    Json,
    Missing,
    closest,
    diagnostic,
    js,
    splice,
)

MACROS = frozenset({"all", "exists", "filter", "map"})
CONVERSIONS = frozenset({"int", "double", "string", "timestamp", "duration"})
GLOBALS = frozenset({"has", "size", "matches"} | CONVERSIONS)
METHODS = frozenset({"size", "contains", "startsWith", "endsWith", "matches"} | MACROS)

# Functions of other languages and the CEL function that replaces them, if any.
FOREIGN_FUNCTIONS: dict[str, str | None] = {
    "parseInt": "int",
    "parseFloat": "double",
    "Number": "double",
    "String": "string",
    "Boolean": None,
    "len": "size",
    "str": "string",
    "float": "double",
    "isNaN": None,
}
FOREIGN_NAMESPACES = frozenset({"Math", "JSON", "Object", "Array", "Number", "String", "Date"})

# Methods of JavaScript and the CEL counterpart, described for the message.
FOREIGN_METHODS: dict[str, str] = {
    "includes": "membership is written with 'in' for a list and with contains() for a string",
    "some": "CEL writes it as exists(x, predicate)",
    "every": "CEL writes it as all(x, predicate)",
    "find": "CEL writes it as filter(x, predicate)[0]",
    "toString": "CEL converts with string(x)",
    "indexOf": "the profile has no counterpart; test membership with 'in' or contains()",
    "toLowerCase": "the profile has no case conversion",
    "toUpperCase": "the profile has no case conversion",
    "trim": "the profile has no counterpart",
    "split": "the profile has no counterpart",
    "join": "the profile has no counterpart; build the string with '+'",
    "concat": "CEL joins lists and strings with '+'",
    "slice": "the profile has no counterpart; index single elements with [i]",
    "substring": "the profile has no counterpart",
    "replace": "the profile has no counterpart",
    "reduce": "the profile has no counterpart",
    "forEach": "the profile has no counterpart; use map(x, transform)",
    "push": "values cannot be changed; build a new list with '+'",
    "keys": "iterate over the keys of a map with a macro, such as m.map(k, k)",
    "values": "iterate over the keys of a map with a macro, such as m.map(k, m[k])",
}


@dataclass(frozen=True)
class Facts:
    """What a condition establishes about paths where it is known to be true or false."""

    present: frozenset[str] = frozenset()
    nonnull: frozenset[str] = frozenset()
    variants: tuple[tuple[str, frozenset[str]], ...] = ()

    def union(self, other: Facts) -> Facts:
        """Both sets of facts at once."""
        variants = dict(self.variants)
        for path, tags in other.variants:
            variants[path] = variants[path] & tags if path in variants else tags
        return Facts(
            self.present | other.present,
            self.nonnull | other.nonnull,
            tuple(sorted(variants.items())),
        )

    def variants_of(self, path: str | None) -> frozenset[str] | None:
        """The tags a union at `path` may still have, or None when nothing is known."""
        for candidate, tags in self.variants:
            if candidate == path:
                return tags
        return None


NO_FACTS = Facts()


@dataclass
class CheckResult:
    """The type of an expression and the diagnostics of checking it."""

    type: Type
    diagnostics: list[Diagnostic] = field(default_factory=list[Diagnostic])

    @property
    def ok(self) -> bool:
        """Whether the expression is well-typed."""
        return not self.diagnostics


def check(text: str, node: Node, variables: Mapping[str, Type]) -> CheckResult:
    """Type-check a parsed expression in an environment of variables."""
    checker = Checker(text, dict(variables))
    result = checker.check(node, NO_FACTS, {})
    return CheckResult(result, checker.diagnostics)


class Checker:
    """The checker of one expression."""

    def __init__(self, text: str, variables: dict[str, Type]) -> None:
        self.text = text
        self.variables = variables
        self.diagnostics: list[Diagnostic] = []
        self.types: dict[int, Type] = {}

    # Helpers.

    def src(self, node: Node) -> str:
        return self.text[node.start : node.end].strip()

    def report(
        self,
        code: str,
        message: str,
        node: Node | tuple[int, int],
        *,
        expected: Json | Missing = MISSING,
        actual: Json | Missing = MISSING,
        fix: str | None = None,
        replacement: str | None = None,
    ) -> Type:
        span = node if isinstance(node, tuple) else (node.start, node.end)
        self.diagnostics.append(
            diagnostic(
                code,
                message,
                span,
                expected=expected,
                actual=actual,
                fix=fix,
                replacement=replacement,
            )
        )
        return t.ERROR

    def take_optional_read(self, node: Node) -> bool:
        """Withdraw a PGX205 just reported for `node`; the caller reports a better code."""
        for i in range(len(self.diagnostics) - 1, -1, -1):
            found = self.diagnostics[i]
            if found.code == "PGX205" and (found.start, found.end) == (node.start, node.end):
                del self.diagnostics[i]
                return True
        return False

    def env(self, scopes: dict[str, Type]) -> dict[str, Type]:
        return {**self.variables, **scopes}

    # The checker proper.

    def check(self, node: Node, facts: Facts, scopes: dict[str, Type]) -> Type:
        result = self._check(node, facts, scopes)
        if isinstance(result, t.NullableT) and path_of(node) in facts.nonnull:
            result = result.inner
        self.types[id(node)] = result
        return result

    def _check(self, node: Node, facts: Facts, scopes: dict[str, Type]) -> Type:
        if isinstance(node, Literal):
            value = node.value
            if value is None:
                return t.NULL
            if isinstance(value, bool):
                return t.BOOL
            if isinstance(value, int):
                return t.INT
            if isinstance(value, float):
                return t.DOUBLE
            return t.STRING
        if isinstance(node, Ident):
            return self.ident(node, scopes)
        if isinstance(node, Select):
            return self.select(node, facts, scopes)
        if isinstance(node, Index):
            return self.index(node, facts, scopes)
        if isinstance(node, Call):
            return self.call(node, facts, scopes)
        if isinstance(node, ListLit):
            return self.list_literal(node, facts, scopes)
        if isinstance(node, MapLit):
            return self.map_literal(node, facts, scopes)
        if isinstance(node, Unary):
            return self.unary(node, facts, scopes)
        if isinstance(node, Binary):
            return self.binary(node, facts, scopes)
        if isinstance(node, Cond):
            return self.conditional(node, facts, scopes)
        return self.coalesce(node, facts, scopes)

    def ident(self, node: Ident, scopes: dict[str, Type]) -> Type:
        env = self.env(scopes)
        if node.name in env:
            found = env[node.name]
            if isinstance(found, t.Untyped):
                return self.untyped(node, found)
            return found
        if node.name == "undefined":
            return self.report(
                "PGX108",
                "'undefined' does not exist in CEL; an absent field is tested with has().",
                node,
                fix="Test presence with has(object.field).",
            )
        if node.name in FOREIGN_NAMESPACES:
            return self.report(
                "PGX113",
                f"'{node.name}' is an object of JavaScript and does not exist in CEL.",
                node,
                actual=node.name,
                fix="Use the functions of the profile: size(), int(), double(), string().",
            )
        known = sorted(env)
        suggestion = closest(node.name, known)
        return self.report(
            "PGX201",
            f"The variable '{node.name}' is not known"
            + (f"; did you mean '{suggestion}'?" if suggestion else "."),
            node,
            expected=js(known),
            actual=node.name,
            fix=f"Replace '{node.name}' with '{suggestion}'." if suggestion else None,
            replacement=splice(self.text, node.start, node.end, suggestion) if suggestion else None,
        )

    def untyped(self, node: Node, found: t.Untyped) -> Type:
        return self.report(
            "PGX217",
            f"{self.src(node)} has a schema that has no type in the profile.",
            node,
            actual=found.pointer,
            fix="Give the schema a type within the type profile.",
        )

    def unnull(self, operand_type: Type, operand: Node, facts: Facts, why: str) -> Type:
        """Return the type without null, reporting PGX206 if the value was not tested."""
        if not isinstance(operand_type, t.NullableT):
            return operand_type
        path = path_of(operand)
        if path is None or path not in facts.nonnull:
            src = self.src(operand)
            self.report(
                "PGX206",
                f"{src} may be null and must be tested before it is {why}.",
                operand,
                expected=t.name(operand_type.inner),
                actual=t.name(operand_type),
                fix=f"Test it first: {src} != null ? ... : <default>.",
            )
            return t.ERROR
        return operand_type.inner

    def select(self, node: Select, facts: Facts, scopes: dict[str, Type]) -> Type:
        base = self.check(node.operand, facts, scopes)
        base = self.unnull(base, node.operand, facts, "read from")
        return self.field(base, node.field, node, (node.field_start, node.end), facts)

    def field(
        self,
        base: Type,
        name: str,
        node: Node,
        name_span: tuple[int, int],
        facts: Facts,
        *,
        reading: bool = True,
    ) -> Type:
        """The type of field `name` of a value of type `base`, as read by `node`."""
        operand = node.operand if isinstance(node, Select | Index) else node
        owner = self.src(operand)
        if isinstance(base, t.ErrorT):
            return t.ERROR
        if isinstance(base, t.Untyped):
            return self.untyped(operand, base)
        path = path_of(node)
        if isinstance(base, t.ObjectT):
            found = base.get(name)
            if found is None:
                return self.unknown_field(name, base.names, owner, name_span)
            if reading and not found.required and (path is None or path not in facts.present):
                self.report(
                    "PGX205",
                    f"The field '{name}' of {owner} is optional and may be absent; "
                    "test it with has() before reading it.",
                    node,
                    actual=path,
                    fix=f"Write has({self.src(node)}) ? {self.src(node)} : <default>.",
                )
            if isinstance(found.type, t.Untyped):
                return self.untyped(node, found.type)
            return found.type
        if isinstance(base, t.UnionT):
            tags = facts.variants_of(path_of(operand))
            variants = base.narrowed(tags)
            if name == base.tag:
                return t.EnumT(frozenset(key for key, _ in variants))
            having = [(key, v.get(name)) for key, v in variants if v.get(name) is not None]
            elsewhere = [key for key, v in base.variants if v.get(name) is not None]
            if not having and not elsewhere:
                every = sorted({key for _, v in base.variants for key in v.names})
                return self.unknown_field(name, every, owner, name_span)
            if len(having) < len(variants):
                which = [key for key, _ in having] or elsewhere
                first = which[0]
                return self.report(
                    "PGX209",
                    f"The field '{name}' exists only when {owner}.{base.tag} is "
                    + " or ".join(repr(w) for w in which)
                    + "; test the tag first.",
                    node,
                    expected=js(which),
                    actual=js([key for key, _ in variants]),
                    fix=f"Write {owner}.{base.tag} == '{first}' ? {self.src(node)} : <default>.",
                )
            joined: Type | None = None
            required = True
            for _, found in having:
                assert found is not None
                joined = found.type if joined is None else t.join(joined, found.type)
                required = required and found.required
            if joined is None:
                return self.report(
                    "PGX208",
                    f"The field '{name}' has different types in the variants of {owner}.",
                    node,
                )
            if reading and not required and (path is None or path not in facts.present):
                self.report(
                    "PGX205",
                    f"The field '{name}' of {owner} is optional and may be absent; "
                    "test it with has() before reading it.",
                    node,
                    actual=path,
                    fix=f"Write has({self.src(node)}) ? {self.src(node)} : <default>.",
                )
            return joined
        if isinstance(base, t.MapT):
            return base.value
        if name == "length" and (t.is_string(base) or isinstance(base, t.ListT)):
            dot = name_span[0] - 1
            return self.report(
                "PGX105",
                f"{an(base)} has no field 'length'; its size is size().",
                name_span,
                fix="Replace '.length' with '.size()'.",
                replacement=splice(self.text, dot, name_span[1], ".size()"),
            )
        return self.report(
            "PGX202",
            f"A value of type {t.name(base)} has no fields; '{name}' cannot be selected.",
            name_span,
            expected=[],
            actual=name,
        )

    def unknown_field(self, name: str, names: list[str], owner: str, span: tuple[int, int]) -> Type:
        suggestion = closest(name, names)
        return self.report(
            "PGX202",
            f"The field '{name}' does not exist on {owner}"
            + (f"; did you mean '{suggestion}'?" if suggestion else "."),
            span,
            expected=js(sorted(names)),
            actual=name,
            fix=f"Replace '{name}' with '{suggestion}'." if suggestion else None,
            replacement=splice(self.text, span[0], span[1], suggestion) if suggestion else None,
        )

    def index(self, node: Index, facts: Facts, scopes: dict[str, Type]) -> Type:
        base = self.check(node.operand, facts, scopes)
        base = self.unnull(base, node.operand, facts, "indexed")
        key = self.check(node.index, facts, scopes)
        if isinstance(base, t.ErrorT) or isinstance(key, t.ErrorT):
            return t.ERROR
        if isinstance(base, t.ListT):
            if key != t.INT:
                return self.report(
                    "PGX213",
                    f"A list is indexed with an int, not {an(key)}.",
                    node.index,
                    expected="int",
                    actual=t.name(key),
                )
            return base.elem
        if isinstance(base, t.MapT):
            if not t.is_string(key):
                return self.report(
                    "PGX213",
                    f"A map is indexed with a string, not {an(key)}.",
                    node.index,
                    expected="string",
                    actual=t.name(key),
                )
            return base.value
        if isinstance(base, t.ObjectT | t.UnionT | t.Untyped):
            if isinstance(node.index, Literal) and isinstance(node.index.value, str):
                return self.field(
                    base, node.index.value, node, (node.index.start, node.index.end), facts
                )
            return self.report(
                "PGX213",
                "A field of an object is selected by its name, written as a string literal.",
                node.index,
                expected="string literal",
                actual=t.name(key),
            )
        return self.report(
            "PGX213",
            f"A value of type {t.name(base)} cannot be indexed.",
            node,
            expected="list or map",
            actual=t.name(base),
        )

    # Calls.

    def call(self, node: Call, facts: Facts, scopes: dict[str, Type]) -> Type:
        if node.target is None:
            return self.global_call(node, facts, scopes)
        target = node.target
        if (
            isinstance(target, Ident)
            and target.name in FOREIGN_NAMESPACES
            and target.name not in self.env(scopes)
        ):
            return self.report(
                "PGX113",
                f"'{target.name}.{node.name}' is a function of JavaScript and has no counterpart "
                "in the profile.",
                node,
                actual=f"{target.name}.{node.name}",
                fix="Rewrite it with the operators and macros of the profile.",
            )
        if node.name in MACROS and len(node.args) == 2:
            return self.macro(node, facts, scopes)
        if node.name == "exists_one":
            return self.report(
                "PGX204",
                "The macro exists_one is not part of the profile.",
                (node.name_start, node.end),
                actual="exists_one",
                fix="Write list.filter(x, predicate).size() == 1.",
            )
        if node.name == "map" and len(node.args) == 3:
            return self.report(
                "PGX211",
                "The three-argument map(x, p, t) is not part of the profile.",
                (node.name_start, node.end),
                fix="Write list.filter(x, p).map(x, t).",
            )
        if node.name in MACROS:
            return self.report(
                "PGX211",
                f"The macro {node.name} takes two arguments: a variable and an expression.",
                (node.name_start, node.end),
                expected=2,
                actual=len(node.args),
            )
        receiver = self.check(target, facts, scopes)
        receiver = self.unnull(receiver, target, facts, "used")
        if node.name in FOREIGN_METHODS and not isinstance(receiver, t.ErrorT):
            return self.foreign_method(node, target, receiver)
        args = [self.check(arg, facts, scopes) for arg in node.args]
        if isinstance(receiver, t.ErrorT) or any(isinstance(a, t.ErrorT) for a in args):
            return t.ERROR
        name = node.name
        span = (node.name_start, node.end)
        if name == "size" and not args:
            if t.is_string(receiver) or isinstance(receiver, t.ListT | t.MapT):
                return t.INT
        elif name in ("contains", "startsWith", "endsWith") and len(args) == 1:
            if t.is_string(receiver) and t.is_string(args[0]):
                return t.BOOL
            if name == "contains" and isinstance(receiver, t.ListT):
                arg = self.src(node.args[0])
                return self.report(
                    "PGX111",
                    "Lists have no method 'contains'; membership is written with 'in'.",
                    span,
                    fix=f"Write {arg} in {self.src(target)}.",
                    replacement=splice(
                        self.text, node.start, node.end, f"{arg} in {self.src(target)}"
                    ),
                )
        elif name == "matches" and len(args) == 1:
            if t.is_string(receiver) and t.is_string(args[0]):
                self.pattern(node.args[0])
                return t.BOOL
        elif name == "length":
            return self.report(
                "PGX105",
                f"{an(receiver)} has no method 'length'; its size is size().",
                span,
                fix="Replace '.length()' with '.size()'.",
                replacement=splice(self.text, node.name_start, node.end, "size()"),
            )
        if name not in METHODS:
            suggestion = closest(name, METHODS)
            return self.report(
                "PGX204",
                f"There is no method '{name}'"
                + (f"; did you mean '{suggestion}'?" if suggestion else "."),
                span,
                actual=name,
                fix=f"Replace '{name}' with '{suggestion}'." if suggestion else None,
            )
        return self.report(
            "PGX204",
            f"The method '{name}' does not apply to {an(receiver)} with arguments "
            f"({', '.join(t.name(a) for a in args)}).",
            span,
            expected=js(_METHOD_SIGNATURES.get(name, [])),
            actual=js([t.name(receiver), *(t.name(a) for a in args)]),
        )

    def foreign_method(self, node: Call, target: Node, receiver: Type) -> Type:
        name = node.name
        span = (node.name_start, node.end)
        recv = self.src(target)
        replacement: str | None = None
        fix: str | None = None
        args = [self.src(a) for a in node.args]
        if name == "includes" and len(args) == 1:
            if isinstance(receiver, t.ListT):
                fix = f"Write {args[0]} in {recv}."
                replacement = splice(self.text, node.start, node.end, f"{args[0]} in {recv}")
            elif t.is_string(receiver):
                fix = f"Write {recv}.contains({args[0]})."
                replacement = splice(self.text, node.name_start, node.name_start + 8, "contains")
        elif name in ("some", "every") and len(args) == 2:
            new = "exists" if name == "some" else "all"
            fix = f"Replace '{name}' with '{new}'."
            replacement = splice(self.text, node.name_start, node.name_start + len(name), new)
        elif name == "find" and len(args) == 2:
            fix = f"Write {recv}.filter({args[0]}, {args[1]})[0]."
            replacement = (
                self.text[: node.name_start]
                + "filter"
                + self.text[node.name_start + 4 : node.end]
                + "[0]"
                + self.text[node.end :]
            )
        elif name == "toString" and not args:
            fix = f"Write string({recv})."
            replacement = splice(self.text, node.start, node.end, f"string({recv})")
        kind = t.name(receiver)
        return self.report(
            "PGX111",
            f"A {kind} has no method '{name}' in CEL; {FOREIGN_METHODS[name]}.",
            span,
            actual=name,
            fix=fix or "Rewrite it with the functions and macros of the profile.",
            replacement=replacement,
        )

    def global_call(self, node: Call, facts: Facts, scopes: dict[str, Type]) -> Type:
        name = node.name
        span = (node.start, node.end)
        if name == "has":
            return self.has(node, facts, scopes)
        if name in FOREIGN_FUNCTIONS and name not in GLOBALS:
            new = FOREIGN_FUNCTIONS[name]
            if new is None:
                return self.report(
                    "PGX113",
                    f"'{name}' is a function of another language and has no counterpart in CEL.",
                    span,
                    actual=name,
                    fix="Rewrite it with the operators of the profile.",
                )
            return self.report(
                "PGX113",
                f"'{name}' is a function of another language; CEL writes it as {new}().",
                span,
                actual=name,
                fix=f"Write {new}(...).",
                replacement=splice(self.text, node.start, node.start + len(name), new),
            )
        args = [self.check(arg, facts, scopes) for arg in node.args]
        args = [self.unnull(a, n, facts, "converted") for a, n in zip(args, node.args, strict=True)]
        if any(isinstance(a, t.ErrorT) for a in args):
            return t.ERROR
        if name == "size" and len(args) == 1:
            if t.is_string(args[0]) or isinstance(args[0], t.ListT | t.MapT):
                return t.INT
        elif name == "matches" and len(args) == 2:
            if t.is_string(args[0]) and t.is_string(args[1]):
                self.pattern(node.args[1])
                return t.BOOL
        elif name in CONVERSIONS and len(args) == 1:
            result = self.conversion(name, args[0], node.args[0])
            if result is not None:
                return result
        elif name not in GLOBALS:
            suggestion = closest(name, GLOBALS)
            return self.report(
                "PGX204",
                f"There is no function '{name}'"
                + (f"; did you mean '{suggestion}'?" if suggestion else "."),
                (node.name_start, node.name_start + len(name)),
                actual=name,
                fix=f"Replace '{name}' with '{suggestion}'." if suggestion else None,
            )
        return self.report(
            "PGX204",
            f"The function '{name}' does not apply to arguments "
            f"({', '.join(t.name(a) for a in args)}).",
            span,
            expected=js(_FUNCTION_SIGNATURES.get(name, [])),
            actual=js([t.name(a) for a in args]),
        )

    def conversion(self, name: str, arg: Type, node: Node) -> Type | None:
        string_like = t.is_string(arg)
        if name == "int" and (arg in (t.INT, t.DOUBLE) or string_like):
            return t.INT
        if name == "double" and (arg in (t.INT, t.DOUBLE) or string_like):
            return t.DOUBLE
        if name == "string" and (
            string_like or arg in (t.INT, t.DOUBLE, t.BOOL, t.TIMESTAMP, t.DURATION)
        ):
            return t.STRING
        if name in ("timestamp", "duration") and string_like:
            if isinstance(node, Literal) and isinstance(node.value, str):
                try:
                    if name == "timestamp":
                        Timestamp.parse(node.value)
                    else:
                        Duration.parse(node.value)
                except ValueRangeError:
                    self.report(
                        "PGX218",
                        f"{node.value!r} is not a valid {name}.",
                        node,
                        actual=node.value,
                        fix=(
                            "Write an RFC 3339 date-time, such as '2026-01-31T09:00:00Z'."
                            if name == "timestamp"
                            else "Write a duration such as '90s', '1h30m' or '48h'."
                        ),
                    )
                    return t.ERROR
            return t.TIMESTAMP if name == "timestamp" else t.DURATION
        return None

    def pattern(self, node: Node) -> None:
        if not (isinstance(node, Literal) and isinstance(node.value, str)):
            self.report(
                "PGX212",
                "The pattern of matches() must be a string literal.",
                node,
                fix="Write the pattern as a literal.",
            )
            return
        problem = pattern_problem(node.value)
        if problem is not None:
            self.report(
                "PGX212",
                f"The pattern is not in the portable subset: {problem}.",
                node,
                actual=node.value,
            )

    def has(self, node: Call, facts: Facts, scopes: dict[str, Type]) -> Type:
        if len(node.args) != 1 or not isinstance(node.args[0], Select):
            return self.report(
                "PGX210",
                "The argument of has() must be a field selection, such as has(input.note).",
                node,
            )
        arg = node.args[0]
        base = self.check(arg.operand, facts, scopes)
        base = self.unnull(base, arg.operand, facts, "tested")
        if isinstance(base, t.ErrorT):
            return t.BOOL
        if isinstance(base, t.ObjectT | t.UnionT | t.MapT | t.Untyped):
            self.field(base, arg.field, arg, (arg.field_start, arg.end), facts, reading=False)
            return t.BOOL
        return self.report(
            "PGX210",
            f"has() tests a field of an object or a key of a map, not of {an(base)}.",
            node,
            actual=t.name(base),
        )

    def macro(self, node: Call, facts: Facts, scopes: dict[str, Type]) -> Type:
        assert node.target is not None
        variable, body = node.args
        receiver = self.check(node.target, facts, scopes)
        receiver = self.unnull(receiver, node.target, facts, "iterated")
        if not isinstance(variable, Ident):
            self.report(
                "PGX211",
                f"The first argument of {node.name} must be the name of the iteration variable.",
                variable,
            )
            return t.ERROR
        if variable.name in self.env(scopes):
            self.report(
                "PGX211",
                f"The iteration variable '{variable.name}' hides a variable of the same name.",
                variable,
                actual=variable.name,
                fix="Choose another name for the iteration variable.",
            )
            return t.ERROR
        if isinstance(receiver, t.ErrorT):
            return t.ERROR
        if isinstance(receiver, t.ListT):
            element = receiver.elem
        elif isinstance(receiver, t.MapT):
            element = t.STRING
        else:
            return self.report(
                "PGX204",
                f"The macro {node.name} iterates over a list or a map, not a {t.name(receiver)}.",
                (node.name_start, node.end),
                expected=["list", "map"],
                actual=t.name(receiver),
            )
        if element == t.NEVER:
            # An empty list literal: the body is never evaluated, so its type does not matter.
            self.check(body, facts, {**scopes, variable.name: t.ERROR})
            return t.ListT(t.NEVER) if node.name in ("map", "filter") else t.BOOL
        inner = self.check(body, facts, {**scopes, variable.name: element})
        if isinstance(inner, t.ErrorT):
            return t.ERROR
        if node.name == "map":
            return t.ListT(inner)
        self.condition(body, inner)
        if node.name == "filter":
            return t.ListT(element)
        return t.BOOL

    # Operators.

    def condition(self, node: Node, found: Type) -> None:
        """Report PGX117 if a condition is not a bool, with the test that was probably meant."""
        if found == t.BOOL or isinstance(found, t.ErrorT):
            return
        optional = self.take_optional_read(node)
        src = self.src(node)
        if optional:
            meant = f"has({src})"
        elif isinstance(found, t.NullableT):
            meant = f"{src} != null"
        elif t.is_string(found) or isinstance(found, t.ListT | t.MapT):
            meant = f"size({src}) > 0"
        elif found in (t.INT, t.DOUBLE):
            meant = f"{src} != 0"
        else:
            meant = ""
        self.report(
            "PGX117",
            f"A condition must be a bool; {src} is {an(found)}, and CEL has no truthiness.",
            node,
            expected="bool",
            actual=t.name(found),
            fix=f"Write {meant}." if meant else "Write a comparison that yields a bool.",
            replacement=splice(self.text, node.start, node.end, meant) if meant else None,
        )

    def unary(self, node: Unary, facts: Facts, scopes: dict[str, Type]) -> Type:
        operand = self.check(node.operand, facts, scopes)
        if node.op == "!":
            self.condition(node.operand, operand)
            return t.BOOL
        operand = self.unnull(operand, node.operand, facts, "negated")
        if isinstance(operand, t.ErrorT):
            return t.ERROR
        if operand in (t.INT, t.DOUBLE, t.DURATION):
            return operand
        return self.report(
            "PGX203",
            f"'-' does not apply to {an(operand)}.",
            node,
            expected=["int", "double", "duration"],
            actual=t.name(operand),
        )

    def binary(self, node: Binary, facts: Facts, scopes: dict[str, Type]) -> Type:
        op = node.op
        if op in ("&&", "||"):
            left = self.check(node.left, facts, scopes)
            self.condition(node.left, left)
            known = self.facts_of(node.left, op == "&&")
            right = self.check(node.right, facts.union(known), scopes)
            self.condition(node.right, right)
            return t.BOOL
        if op in ("==", "!="):
            return self.equality(node, facts, scopes)
        if op == "in":
            return self.membership(node, facts, scopes)
        if op in ("<", "<=", ">", ">="):
            return self.ordering(node, facts, scopes)
        if op == "-":
            hyphen = self.hyphenated(node, facts, scopes)
            if hyphen is not None:
                return hyphen
        return self.arithmetic(node, facts, scopes)

    def equality(self, node: Binary, facts: Facts, scopes: dict[str, Type]) -> Type:
        for this, other in ((node.left, node.right), (node.right, node.left)):
            if isinstance(this, Ident) and this.name == "undefined" and this.name not in scopes:
                self.check(other, facts, scopes)
                self.take_optional_read(other)
                test = f"has({self.src(other)})" if node.op == "!=" else f"!has({self.src(other)})"
                return self.report(
                    "PGX108",
                    "'undefined' does not exist in CEL; an absent field is tested with has().",
                    node,
                    fix=f"Write {test}.",
                    replacement=splice(self.text, node.start, node.end, test)
                    if isinstance(other, Select)
                    else None,
                )
        for this, other in ((node.left, node.right), (node.right, node.left)):
            if isinstance(this, Literal) and this.value is None:
                found = self.check(other, facts, scopes)
                if self.take_optional_read(other):
                    test = (
                        f"has({self.src(other)})" if node.op == "!=" else f"!has({self.src(other)})"
                    )
                    return self.report(
                        "PGX114",
                        f"The field {self.src(other)} is optional: when it is absent it is not "
                        "null, and reading it is an error; test presence with has().",
                        node,
                        fix=f"Write {test}.",
                        replacement=splice(self.text, node.start, node.end, test),
                    )
                if isinstance(found, t.NullableT | t.ErrorT) or found == t.NULL:
                    return t.BOOL
                return self.report(
                    "PGX215",
                    f"{self.src(other)} is {an(found)} and can never be null.",
                    node,
                    actual=t.name(found),
                    fix="Remove the comparison with null.",
                )
        left = self.check(node.left, facts, scopes)
        right = self.check(node.right, facts, scopes)
        if isinstance(left, t.ErrorT) or isinstance(right, t.ErrorT):
            return t.BOOL
        bare_left, bare_right = _strip(left), _strip(right)
        if t.is_number(bare_left) and t.is_number(bare_right):
            return t.BOOL
        if t.join(bare_left, bare_right) is None:
            return self.report(
                "PGX203",
                f"'{node.op}' compares values of one type; {self.src(node.left)} is a "
                f"{t.name(left)} and {self.src(node.right)} is {an(right)}.",
                node,
                expected=t.name(left),
                actual=t.name(right),
                fix=_conversion_hint(left, right),
            )
        self.enum_literal(bare_left, node.right)
        self.enum_literal(bare_right, node.left)
        return t.BOOL

    def enum_literal(self, enum: Type, node: Node) -> None:
        if not isinstance(enum, t.EnumT):
            return
        if not (isinstance(node, Literal) and isinstance(node.value, str)):
            return
        if node.value in enum.values:
            return
        suggestion = closest(node.value, enum.values)
        quote = self.text[node.start]
        quote = quote if quote in "'\"" else "'"
        self.report(
            "PGX207",
            f"{node.value!r} is not one of the values the schema allows"
            + (f"; did you mean {suggestion!r}?" if suggestion else "."),
            node,
            expected=js(sorted(enum.values)),
            actual=node.value,
            fix=f"Replace {node.value!r} with {suggestion!r}." if suggestion else None,
            replacement=splice(self.text, node.start, node.end, f"{quote}{suggestion}{quote}")
            if suggestion
            else None,
        )

    def membership(self, node: Binary, facts: Facts, scopes: dict[str, Type]) -> Type:
        left = self.check(node.left, facts, scopes)
        right = self.check(node.right, facts, scopes)
        right = self.unnull(right, node.right, facts, "searched")
        if isinstance(left, t.ErrorT) or isinstance(right, t.ErrorT):
            return t.BOOL
        if isinstance(right, t.ListT):
            element = right.elem
            if (t.is_number(left) and t.is_number(element)) or t.join(left, element) is not None:
                if isinstance(node.right, ListLit):
                    for item in node.right.items:
                        self.enum_literal(_strip(left), item)
                return t.BOOL
        elif isinstance(right, t.MapT):
            if t.is_string(left):
                return t.BOOL
        elif isinstance(right, t.ObjectT | t.UnionT):
            key = node.left
            replacement = None
            if isinstance(key, Literal) and isinstance(key.value, str):
                test = f"has({self.src(node.right)}.{key.value})"
                replacement = splice(self.text, node.start, node.end, test)
            return self.report(
                "PGX214",
                f"{self.src(node.right)} is an object; whether it has a field is tested with "
                "has().",
                node,
                fix="Write has(object.field).",
                replacement=replacement,
            )
        elif t.is_string(right) and t.is_string(left):
            test = f"{self.src(node.right)}.contains({self.src(node.left)})"
            return self.report(
                "PGX214",
                "'in' does not search a string; a substring is tested with contains().",
                node,
                fix=f"Write {test}.",
                replacement=splice(self.text, node.start, node.end, test),
            )
        return self.report(
            "PGX214",
            f"'in' tests {an(left)} against {an(right)}, which does not fit.",
            node,
            expected="list or map of the left operand's type",
            actual=t.name(right),
        )

    def ordering(self, node: Binary, facts: Facts, scopes: dict[str, Type]) -> Type:
        left = self.check(node.left, facts, scopes)
        right = self.check(node.right, facts, scopes)
        left = self.unnull(left, node.left, facts, "compared")
        right = self.unnull(right, node.right, facts, "compared")
        if isinstance(left, t.ErrorT) or isinstance(right, t.ErrorT):
            return t.BOOL
        if t.is_number(left) and t.is_number(right):
            return t.BOOL
        if t.is_string(left) and t.is_string(right):
            return t.BOOL
        if left == right and left in (t.TIMESTAMP, t.DURATION):
            return t.BOOL
        return self.report(
            "PGX203",
            f"'{node.op}' cannot compare {an(left)} with {an(right)}.",
            node,
            expected=t.name(left),
            actual=t.name(right),
            fix=_conversion_hint(left, right),
        )

    def hyphenated(self, node: Binary, facts: Facts, scopes: dict[str, Type]) -> Type | None:
        """Recognise `steps.check-stock.output` read as `steps.check - stock.output`."""
        left, right = node.left, node.right
        if not isinstance(left, Select):
            return None
        root: Node = right
        while isinstance(root, Select | Index) or (
            isinstance(root, Call) and root.target is not None
        ):
            root = root.operand if isinstance(root, Select | Index) else root.target  # type: ignore[assignment]
        if not isinstance(root, Ident) or root.name in self.env(scopes):
            return None
        saved = len(self.diagnostics)
        base = self.check(left.operand, facts, scopes)
        del self.diagnostics[saved:]
        joined = f"{left.field}-{root.name}"
        if not isinstance(base, t.ObjectT) or base.get(left.field) is not None:
            return None
        if base.get(joined) is None:
            return None
        replacement = self.text[: left.field_start - 1] + f"['{joined}']" + self.text[root.end :]
        return self.report(
            "PGX119",
            f"'{joined}' is read as '{left.field}' minus '{root.name}'; a name with a hyphen is "
            "selected with an index.",
            (left.field_start, root.end),
            fix=f"Write {self.src(left.operand)}['{joined}'].",
            replacement=replacement,
        )

    def arithmetic(self, node: Binary, facts: Facts, scopes: dict[str, Type]) -> Type:
        op = node.op
        left = self.check(node.left, facts, scopes)
        right = self.check(node.right, facts, scopes)
        left = self.unnull(left, node.left, facts, "used in arithmetic")
        right = self.unnull(right, node.right, facts, "used in arithmetic")
        if isinstance(left, t.ErrorT) or isinstance(right, t.ErrorT):
            return t.ERROR
        pair = (left, right)
        if op in ("+", "-", "*", "/") and left == right and left in (t.INT, t.DOUBLE):
            return left
        if op == "%" and pair == (t.INT, t.INT):
            return t.INT
        if op == "+":
            if t.is_string(left) and t.is_string(right):
                return t.STRING
            if isinstance(left, t.ListT) and isinstance(right, t.ListT):
                joined = t.join(left, right)
                if joined is not None:
                    return joined
            if pair in ((t.TIMESTAMP, t.DURATION), (t.DURATION, t.TIMESTAMP)):
                return t.TIMESTAMP
            if pair == (t.DURATION, t.DURATION):
                return t.DURATION
            scalars = (t.INT, t.DOUBLE, t.BOOL)
            if t.is_string(left) and right in scalars:
                return self.concatenation(node, node.right, right)
            if t.is_string(right) and left in scalars:
                return self.concatenation(node, node.left, left)
        if op == "-":
            if pair == (t.TIMESTAMP, t.TIMESTAMP):
                return t.DURATION
            if pair in ((t.TIMESTAMP, t.DURATION), (t.DURATION, t.DURATION)):
                return left
        if op in ("+", "-", "*", "/", "%") and t.is_number(left) and t.is_number(right):
            if op == "%":
                return self.report(
                    "PGX203",
                    "'%' is defined on int operands only.",
                    node,
                    expected=["int", "int"],
                    actual=[t.name(left), t.name(right)],
                )
            int_side = node.left if left == t.INT else node.right
            if isinstance(int_side, Literal) and isinstance(int_side.value, int):
                new = f"{int_side.value}.0"
                return self.report(
                    "PGX115",
                    f"Arithmetic does not mix double and int: {self.src(int_side)} is an int.",
                    node,
                    expected=["double", "double"],
                    actual=[t.name(left), t.name(right)],
                    fix=f"Write the literal as {new}.",
                    replacement=splice(self.text, int_side.start, int_side.end, new),
                )
            return self.report(
                "PGX115",
                f"Arithmetic does not mix double and int: {self.src(int_side)} is an int.",
                node,
                expected=["double", "double"],
                actual=[t.name(left), t.name(right)],
                fix=f"Convert it with double({self.src(int_side)}), or keep both sides int.",
            )
        return self.report(
            "PGX203",
            f"'{op}' does not apply to {an(left)} and {an(right)}.",
            node,
            expected=js(_ARITHMETIC_SIGNATURES[op]),
            actual=[t.name(left), t.name(right)],
        )

    def concatenation(self, node: Binary, other: Node, other_type: Type) -> Type:
        converted = f"string({self.src(other)})"
        return self.report(
            "PGX112",
            f"'+' joins two strings; {self.src(other)} is {an(other_type)}.",
            node,
            expected=["string", "string"],
            actual=t.name(other_type),
            fix=f"Convert it with {converted}.",
            replacement=splice(self.text, other.start, other.end, converted),
        )

    def conditional(self, node: Cond, facts: Facts, scopes: dict[str, Type]) -> Type:
        cond = self.check(node.cond, facts, scopes)
        self.condition(node.cond, cond)
        then = self.check(node.then, facts.union(self.facts_of(node.cond, True)), scopes)
        otherwise = self.check(node.otherwise, facts.union(self.facts_of(node.cond, False)), scopes)
        joined = t.join(then, otherwise)
        if joined is None:
            return self.report(
                "PGX208",
                f"The branches of '?:' have different types: {t.name(then)} and "
                f"{t.name(otherwise)}.",
                node,
                expected=t.name(then),
                actual=t.name(otherwise),
                fix=_conversion_hint(then, otherwise),
            )
        return joined

    def list_literal(self, node: ListLit, facts: Facts, scopes: dict[str, Type]) -> Type:
        element: Type = t.NEVER
        for item in node.items:
            found = self.check(item, facts, scopes)
            joined = t.join(element, found)
            if joined is None:
                return self.report(
                    "PGX208",
                    f"The elements of a list have one type; {self.src(item)} is a "
                    f"{t.name(found)}, the others are {t.name(element)}.",
                    item,
                    expected=t.name(element),
                    actual=t.name(found),
                )
            element = joined
        return t.ListT(element)

    def map_literal(self, node: MapLit, facts: Facts, scopes: dict[str, Type]) -> Type:
        keys = [key.value for key, _ in node.entries if isinstance(key, Literal)]
        if (
            len(keys) == len(node.entries)
            and all(isinstance(k, str) for k in keys)
            and len(set(keys)) == len(keys)
        ):
            fields = tuple(
                (str(key.value), t.Field(self.check(value, facts, scopes), True))  # type: ignore[union-attr]
                for key, value in node.entries
            )
            if any(isinstance(f.type, t.ErrorT) for _, f in fields):
                return t.ERROR
            return t.ObjectT(fields)
        value_type: Type = t.NEVER
        for key, value in node.entries:
            key_type = self.check(key, facts, scopes)
            if not t.is_string(key_type) and not isinstance(key_type, t.ErrorT):
                return self.report(
                    "PGX208",
                    f"The keys of a map are strings; {self.src(key)} is {an(key_type)}.",
                    key,
                    expected="string",
                    actual=t.name(key_type),
                )
            found = self.check(value, facts, scopes)
            joined = t.join(value_type, found)
            if joined is None:
                return self.report(
                    "PGX208",
                    "The values of a map with computed keys have one type.",
                    value,
                    expected=t.name(value_type),
                    actual=t.name(found),
                )
            value_type = joined
        return t.MapT(value_type)

    def coalesce(self, node: Coalesce, facts: Facts, scopes: dict[str, Type]) -> Type:
        left = self.check(node.left, facts, scopes)
        optional = self.take_optional_read(node.left)
        right = self.check(node.right, facts, scopes)
        src_left, src_right = self.src(node.left), self.src(node.right)
        if optional:
            meant = f"has({src_left}) ? {src_left} : {src_right}"
        elif isinstance(left, t.NullableT):
            meant = f"{src_left} != null ? {src_left} : {src_right}"
        else:
            meant = src_left
        self.report(
            "PGX104",
            "'??' does not exist in CEL; choose a default with has() or a null test and '?:'.",
            (node.op_start, node.op_start + 2),
            fix=f"Write {meant}.",
            replacement=splice(self.text, node.start, node.end, meant),
        )
        return t.join(_strip(left), right) or t.ERROR

    # Narrowing.

    def facts_of(self, node: Node, truth: bool) -> Facts:
        """The facts a condition establishes when it is `truth`."""
        if isinstance(node, Unary) and node.op == "!":
            return self.facts_of(node.operand, not truth)
        if isinstance(node, Binary):
            if node.op == "&&":
                if truth:
                    return self.facts_of(node.left, True).union(self.facts_of(node.right, True))
                return NO_FACTS
            if node.op == "||":
                if not truth:
                    return self.facts_of(node.left, False).union(self.facts_of(node.right, False))
                return NO_FACTS
            if node.op in ("==", "!="):
                positive = truth == (node.op == "==")
                return self.equality_facts(node.left, node.right, positive)
            if node.op == "in" and truth and isinstance(node.right, ListLit):
                return self.tag_facts(node.left, node.right.items, True)
            return NO_FACTS
        if (
            isinstance(node, Call)
            and node.name == "has"
            and node.target is None
            and truth
            and len(node.args) == 1
        ):
            path = path_of(node.args[0])
            if path is not None:
                return Facts(present=frozenset({path}))
        return NO_FACTS

    def equality_facts(self, left: Node, right: Node, equal: bool) -> Facts:
        for this, other in ((left, right), (right, left)):
            if isinstance(other, Literal) and other.value is None:
                path = path_of(this)
                if path is not None and not equal:
                    return Facts(nonnull=frozenset({path}))
                return NO_FACTS
            if isinstance(other, Literal) and isinstance(other.value, str):
                return self.tag_facts(this, (other,), equal)
        return NO_FACTS

    def tag_facts(self, node: Node, literals: tuple[Node, ...], positive: bool) -> Facts:
        if not isinstance(node, Select):
            return NO_FACTS
        union = self.types.get(id(node.operand))
        if isinstance(union, t.NullableT):
            union = union.inner
        path = path_of(node.operand)
        if not isinstance(union, t.UnionT) or node.field != union.tag or path is None:
            return NO_FACTS
        tags = frozenset(
            lit.value for lit in literals if isinstance(lit, Literal) and isinstance(lit.value, str)
        )
        if not positive:
            tags = frozenset(key for key, _ in union.variants) - tags
        return Facts(variants=((path, tags),))


def an(found: Type) -> str:
    """The name of a type with its indefinite article: 'an int', 'a string'."""
    text = t.name(found)
    return ("an " if text[0] in "aeiou" else "a ") + text


def _strip(found: Type) -> Type:
    return found.inner if isinstance(found, t.NullableT) else found


def _conversion_hint(a: Type, b: Type) -> str | None:
    if {t.is_string(a), t.is_string(b)} == {True} or not (t.is_string(a) or t.is_string(b)):
        return None
    number = a if t.is_number(a) else b if t.is_number(b) else None
    if number is None:
        return None
    return (
        f"Convert one side: {t.name(number)}(…) turns a string into a number, string(…) a "
        "number into a string."
    )


_METHOD_SIGNATURES: dict[str, list[str]] = {
    "size": ["string.size() -> int", "list(A).size() -> int", "map(A).size() -> int"],
    "contains": ["string.contains(string) -> bool"],
    "startsWith": ["string.startsWith(string) -> bool"],
    "endsWith": ["string.endsWith(string) -> bool"],
    "matches": ["string.matches(string) -> bool"],
}
_FUNCTION_SIGNATURES: dict[str, list[str]] = {
    "size": ["size(string) -> int", "size(list(A)) -> int", "size(map(A)) -> int"],
    "matches": ["matches(string, string) -> bool"],
    "int": ["int(int) -> int", "int(double) -> int", "int(string) -> int"],
    "double": ["double(double) -> double", "double(int) -> double", "double(string) -> double"],
    "string": [
        "string(string) -> string",
        "string(int) -> string",
        "string(double) -> string",
        "string(bool) -> string",
        "string(timestamp) -> string",
        "string(duration) -> string",
    ],
    "timestamp": ["timestamp(string) -> timestamp"],
    "duration": ["duration(string) -> duration"],
}
_ARITHMETIC_SIGNATURES: dict[str, list[str]] = {
    "+": [
        "int + int",
        "double + double",
        "string + string",
        "list(A) + list(A)",
        "timestamp + duration",
        "duration + duration",
    ],
    "-": [
        "int - int",
        "double - double",
        "timestamp - timestamp",
        "timestamp - duration",
        "duration - duration",
    ],
    "*": ["int * int", "double * double"],
    "/": ["int / int", "double / double"],
    "%": ["int % int"],
}


def pattern_problem(pattern: str) -> str | None:
    """Return why a pattern is outside the portable subset, or None if it is inside."""
    i = 0
    in_class = False
    while i < len(pattern):
        char = pattern[i]
        if char == "\\":
            escape = pattern[i + 1 : i + 2]
            if escape in ("p", "P"):
                return "Unicode classes \\p{…} are not allowed"
            if escape in ("b", "B") and not in_class:
                return "word boundaries \\b are not allowed"
            if escape == "k" or (escape.isdigit() and escape != "0"):
                return "backreferences are not allowed"
            if escape == "":
                return "the pattern ends with a backslash"
            i += 2
            continue
        if in_class:
            if char == "]":
                in_class = False
        elif char == "[":
            in_class = True
            if pattern.startswith("[^]", i) or pattern.startswith("[]", i):
                i += 2 if pattern.startswith("[]", i) else 3
                continue
        elif char == "(" and pattern.startswith("(?", i) and not pattern.startswith("(?:", i):
            return "only the group forms (…) and (?:…) are allowed"
        i += 1
    try:
        re.compile(pattern)
    except re.error as error:
        return f"it does not compile ({error})"
    return None
