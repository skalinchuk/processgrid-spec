"""The six functions of the CEL extension libraries that the profile adopts.

The prototype of the expression spike predates them: `lowerAscii`, `upperAscii`, `slice`,
`distinct`, `math.greatest` and `math.least` (`profiles/expression-cel.md`, Functions of the
extension libraries). They are added here, on top of the promoted copy and without changing it:
a checker and an evaluator that extend those of the prototype, put in place of the prototype's
in its entry points when this module is imported.
"""

from __future__ import annotations

from collections.abc import Mapping

from authoring_checker.expressions.cel import api
from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.celtypes import Type
from authoring_checker.expressions.cel.checker import NO_FACTS, Checker, CheckResult, Facts
from authoring_checker.expressions.cel.evaluator import (
    EvaluationError,
    Value,
    _Budget,  # pyright: ignore[reportPrivateUsage]
    _Evaluator,  # pyright: ignore[reportPrivateUsage]
    equal,
    fail,
)
from authoring_checker.expressions.cel.nodes import Call, Ident, Node

STRING_METHODS = ("lowerAscii", "upperAscii")
LIST_METHODS = ("slice", "distinct")
MATH = ("greatest", "least")


def _is_math(node: Call, names: Mapping[str, object]) -> bool:
    target = node.target
    return (
        isinstance(target, Ident)
        and target.name == "math"
        and "math" not in names
        and node.name in MATH
    )


class ExtendedChecker(Checker):
    """The prototype's checker with the functions of the extension libraries."""

    def call(self, node: Call, facts: Facts, scopes: dict[str, Type]) -> Type:
        if _is_math(node, self.env(scopes)):
            return self.math(node, facts, scopes)
        target = node.target
        if target is None or node.name not in (*STRING_METHODS, *LIST_METHODS):
            return super().call(node, facts, scopes)
        receiver = self.unnull(self.check(target, facts, scopes), target, facts, "used")
        args = [self.check(arg, facts, scopes) for arg in node.args]
        if isinstance(receiver, t.ErrorT) or any(isinstance(a, t.ErrorT) for a in args):
            return t.ERROR
        span = (node.name_start, node.end)
        name = node.name
        if name in STRING_METHODS and not args and t.is_string(receiver):
            return t.STRING
        if name == "distinct" and not args and isinstance(receiver, t.ListT):
            return receiver
        if (
            name == "slice"
            and isinstance(receiver, t.ListT)
            and len(args) == 2
            and all(a == t.INT for a in args)
        ):
            return receiver
        signatures = {
            "lowerAscii": ["string.lowerAscii() -> string"],
            "upperAscii": ["string.upperAscii() -> string"],
            "slice": ["list(A).slice(int, int) -> list(A)"],
            "distinct": ["list(A).distinct() -> list(A)"],
        }
        return self.report(
            "PGX204",
            f"The method '{name}' does not apply to {t.name(receiver)} with arguments "
            f"({', '.join(t.name(a) for a in args)}).",
            span,
            expected=list(signatures[name]),
            actual=[t.name(receiver), *(t.name(a) for a in args)],
        )

    def math(self, node: Call, facts: Facts, scopes: dict[str, Type]) -> Type:
        args = [
            self.unnull(self.check(arg, facts, scopes), arg, facts, "compared") for arg in node.args
        ]
        if any(isinstance(a, t.ErrorT) for a in args):
            return t.ERROR
        span = (node.start, node.end)
        values = args
        if len(args) == 1 and isinstance(args[0], t.ListT):
            values = [args[0].elem]
        kinds = set(values)
        if values and kinds <= {t.INT, t.DOUBLE}:
            if len(kinds) == 1:
                return values[0]
            return self.report(
                "PGX115",
                f"math.{node.name} does not mix int and double.",
                span,
                expected=["double", "double"],
                actual=[t.name(a) for a in args],
                fix="Convert the int arguments with double(...), or keep them all int.",
            )
        return self.report(
            "PGX204",
            f"math.{node.name} takes ints or doubles, or one list of them, not "
            f"({', '.join(t.name(a) for a in args)}).",
            span,
            expected=[f"math.{node.name}(int, ...)", f"math.{node.name}(list(double))"],
            actual=[t.name(a) for a in args],
        )


def check(text: str, node: Node, variables: Mapping[str, Type]) -> CheckResult:
    """Type-check a parsed expression with the extended checker."""
    checker = ExtendedChecker(text, dict(variables))
    result = checker.check(node, NO_FACTS, {})
    return CheckResult(result, checker.diagnostics)


class ExtendedEvaluator(_Evaluator):
    """The prototype's evaluator with the functions of the extension libraries."""

    def call(self, node: Call, env: dict[str, Value]) -> Value:
        if _is_math(node, env):
            args = [self.eval(arg, env) for arg in node.args]
            if len(args) == 1 and isinstance(args[0], list):
                args = list(args[0])
            if not args:
                raise fail("PGX310", f"math.{node.name} of a list without elements.", node)
            numbers = [a for a in args if isinstance(a, int | float) and not isinstance(a, bool)]
            return max(numbers) if node.name == "greatest" else min(numbers)
        if node.target is None or node.name not in (*STRING_METHODS, *LIST_METHODS):
            return super().call(node, env)
        receiver = self.eval(node.target, env)
        args = [self.eval(arg, env) for arg in node.args]
        if node.name in STRING_METHODS:
            assert isinstance(receiver, str)
            table = (
                str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
                if node.name == "lowerAscii"
                else str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            )
            return receiver.translate(table)
        assert isinstance(receiver, list)
        if node.name == "distinct":
            out: list[Value] = []
            for item in receiver:
                if not any(equal(item, seen) for seen in out):
                    out.append(item)
            return out
        start, end = args
        assert isinstance(start, int) and isinstance(end, int)
        for index in (start, end):
            if not 0 <= index <= len(receiver):
                raise fail(
                    "PGX303",
                    f"The index {index} is outside a list of {len(receiver)} elements.",
                    node,
                    actual=index,
                )
        if start > end:
            raise fail("PGX310", f"slice({start}, {end}) begins after it ends.", node)
        return receiver[start:end]


def evaluate(node: Node, variables: Mapping[str, Value]) -> Value:
    """Evaluate a checked expression with the extended evaluator."""
    return ExtendedEvaluator(_Budget()).eval(node, dict(variables))


def install() -> None:
    """Put the extended checker and evaluator in place in the prototype's entry points."""
    entry_points: dict[str, object] = api.__dict__
    entry_points["check_node"] = check
    entry_points["evaluate"] = evaluate


__all__ = [
    "EvaluationError",
    "ExtendedChecker",
    "ExtendedEvaluator",
    "check",
    "evaluate",
    "install",
]
