"""Evaluator of the restricted CEL profile.

The evaluator assumes a well-typed expression: it is only called after the checker has accepted
it. It still fails safely on a value that does not fit, with an evaluation error.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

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
)
from expressions.cel.values import Duration, Timestamp, ValueRangeError, format_double
from expressions.common.diagnostics import Diagnostic, Json, diagnostic

INT_MIN = -(2**63)
INT_MAX = 2**63 - 1
MAX_VISITS = 100_000

type Value = bool | int | float | str | Timestamp | Duration | list[Value] | dict[str, Value] | None


class EvaluationError(Exception):
    """An error of evaluation, reported as a diagnostic."""

    def __init__(self, found: Diagnostic) -> None:
        super().__init__(found.message)
        self.diagnostic = found


def fail(code: str, message: str, node: Node | None, **extra: Json) -> EvaluationError:
    span = (0, 0) if node is None else (node.start, node.end)
    if "actual" in extra:
        return EvaluationError(diagnostic(code, message, span, actual=extra["actual"]))
    return EvaluationError(diagnostic(code, message, span))


@dataclass
class _Budget:
    visits: int = 0


def evaluate(node: Node, variables: Mapping[str, Value]) -> Value:
    """Evaluate a checked expression with the values of its variables."""
    return _Evaluator(_Budget()).eval(node, dict(variables))


class _Evaluator:
    def __init__(self, budget: _Budget) -> None:
        self.budget = budget

    def eval(self, node: Node, env: dict[str, Value]) -> Value:
        if isinstance(node, Literal):
            return node.value
        if isinstance(node, Ident):
            return env[node.name]
        if isinstance(node, Select):
            base = self.eval(node.operand, env)
            return self.member(base, node.field, node)
        if isinstance(node, Index):
            return self.index(node, env)
        if isinstance(node, Call):
            return self.call(node, env)
        if isinstance(node, ListLit):
            return [self.eval(item, env) for item in node.items]
        if isinstance(node, MapLit):
            out: dict[str, Value] = {}
            for key, value in node.entries:
                key_value = self.eval(key, env)
                assert isinstance(key_value, str)
                out[key_value] = self.eval(value, env)
            return out
        if isinstance(node, Unary):
            return self.unary(node, env)
        if isinstance(node, Binary):
            return self.binary(node, env)
        if isinstance(node, Cond):
            chosen = node.then if self.eval(node.cond, env) is True else node.otherwise
            return self.eval(chosen, env)
        assert isinstance(node, Coalesce)  # rejected by the checker; kept for completeness
        raise fail("PGX104", "'??' cannot be evaluated.", node)

    def member(self, base: Value, name: str, node: Node) -> Value:
        if isinstance(base, dict):
            if name not in base:
                raise fail("PGX304", f"The key '{name}' is not in the map.", node, actual=name)
            return base[name]
        raise fail("PGX304", f"No field '{name}' on a value without fields.", node, actual=name)

    def index(self, node: Index, env: dict[str, Value]) -> Value:
        base = self.eval(node.operand, env)
        key = self.eval(node.index, env)
        if isinstance(base, list):
            assert isinstance(key, int) and not isinstance(key, bool)
            if not 0 <= key < len(base):
                raise fail(
                    "PGX303",
                    f"The index {key} is outside a list of {len(base)} elements.",
                    node,
                    actual=key,
                )
            return base[key]
        assert isinstance(key, str)
        return self.member(base, key, node)

    # Operators.

    def unary(self, node: Unary, env: dict[str, Value]) -> Value:
        value = self.eval(node.operand, env)
        if node.op == "!":
            return value is not True
        if isinstance(value, Duration):
            return self.duration(-value.nanos, node)
        if isinstance(value, float):
            return -value
        assert isinstance(value, int)
        return self.checked_int(-value, node)

    def binary(self, node: Binary, env: dict[str, Value]) -> Value:
        op = node.op
        if op in ("&&", "||"):
            return self.logical(op, node, env)
        left = self.eval(node.left, env)
        right = self.eval(node.right, env)
        if op == "==":
            return equal(left, right)
        if op == "!=":
            return not equal(left, right)
        if op == "in":
            if isinstance(right, list):
                return any(equal(left, item) for item in right)
            assert isinstance(right, dict) and isinstance(left, str)
            return left in right
        if op in ("<", "<=", ">", ">="):
            return compare(op, left, right)
        return self.arithmetic(op, left, right, node)

    def logical(self, op: str, node: Binary, env: dict[str, Value]) -> bool:
        decisive = op == "||"  # the value of an operand that decides the result alone
        error: EvaluationError | None = None
        try:
            left = self.eval(node.left, env)
            if left is decisive:
                return decisive
        except EvaluationError as raised:
            error = raised
        right = self.eval(node.right, env) if error is None else self._try(node.right, env)
        if right is decisive:
            return decisive
        if error is not None:
            raise error
        if isinstance(right, EvaluationError):
            raise right
        return not decisive

    def _try(self, node: Node, env: dict[str, Value]) -> Value | EvaluationError:
        try:
            return self.eval(node, env)
        except EvaluationError as raised:
            return raised

    def arithmetic(self, op: str, left: Value, right: Value, node: Node) -> Value:
        if isinstance(left, str) and isinstance(right, str):
            return left + right
        if isinstance(left, list) and isinstance(right, list):
            return left + right
        if isinstance(left, Timestamp | Duration) or isinstance(right, Timestamp | Duration):
            return self.time_arithmetic(op, left, right, node)
        if isinstance(left, float) or isinstance(right, float):
            assert isinstance(left, float) and isinstance(right, float)
            if op == "+":
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if right == 0.0:
                return math.copysign(math.inf, left) * math.copysign(1, right) if left else math.nan
            return left / right
        assert isinstance(left, int) and isinstance(right, int)
        if op == "+":
            return self.checked_int(left + right, node)
        if op == "-":
            return self.checked_int(left - right, node)
        if op == "*":
            return self.checked_int(left * right, node)
        if right == 0:
            raise fail("PGX301", "Division by zero.", node)
        quotient = abs(left) // abs(right)
        if (left < 0) != (right < 0):
            quotient = -quotient
        if op == "/":
            return self.checked_int(quotient, node)
        return left - right * quotient

    def time_arithmetic(self, op: str, left: Value, right: Value, node: Node) -> Value:
        try:
            if isinstance(left, Timestamp) and isinstance(right, Duration):
                nanos = left.nanos + right.nanos if op == "+" else left.nanos - right.nanos
                return Timestamp(nanos)
            if isinstance(left, Duration) and isinstance(right, Timestamp):
                return Timestamp(left.nanos + right.nanos)
            if isinstance(left, Timestamp) and isinstance(right, Timestamp):
                return Duration(left.nanos - right.nanos)
            assert isinstance(left, Duration) and isinstance(right, Duration)
            return Duration(left.nanos + right.nanos if op == "+" else left.nanos - right.nanos)
        except ValueRangeError as error:
            raise fail("PGX308", f"The result is out of range: {error}.", node) from error

    @staticmethod
    def checked_int(value: int, node: Node) -> int:
        if not INT_MIN <= value <= INT_MAX:
            raise fail("PGX302", "Integer overflow.", node)
        return value

    @staticmethod
    def duration(nanos: int, node: Node) -> Duration:
        try:
            return Duration(nanos)
        except ValueRangeError as error:
            raise fail("PGX308", "The duration is out of range.", node) from error

    # Calls.

    def call(self, node: Call, env: dict[str, Value]) -> Value:
        if node.target is None and node.name == "has":
            arg = node.args[0]
            assert isinstance(arg, Select)
            base = self.eval(arg.operand, env)
            return isinstance(base, dict) and arg.field in base
        if node.target is not None and node.name in ("all", "exists", "filter", "map"):
            return self.macro(node, env)
        target = None if node.target is None else self.eval(node.target, env)
        args = [self.eval(arg, env) for arg in node.args]
        if target is not None:
            args = [target, *args]
        return self.function(node.name, args, node)

    def function(self, name: str, args: list[Value], node: Call) -> Value:
        first = args[0]
        if name == "size":
            assert isinstance(first, str | list | dict)
            return len(first)
        if name in ("contains", "startsWith", "endsWith", "matches"):
            assert isinstance(first, str) and isinstance(args[1], str)
            text, other = first, args[1]
            if name == "contains":
                return other in text
            if name == "startsWith":
                return text.startswith(other)
            if name == "endsWith":
                return text.endswith(other)
            return portable_regex(other).search(text) is not None
        converters: dict[str, Callable[[Value, Call], Value]] = {
            "int": to_int,
            "double": to_double,
            "string": to_string,
            "timestamp": to_timestamp,
            "duration": to_duration,
        }
        return converters[name](first, node)

    def macro(self, node: Call, env: dict[str, Value]) -> Value:
        assert node.target is not None
        variable, body = node.args
        assert isinstance(variable, Ident)
        receiver = self.eval(node.target, env)
        items: list[Value] = []
        if isinstance(receiver, list):
            items.extend(receiver)
        else:
            assert isinstance(receiver, dict)
            items.extend(sorted(receiver))
        name = node.name
        if name in ("all", "exists"):
            decisive = name == "exists"
            error: EvaluationError | None = None
            for item in items:
                self.visit(node)
                result = self._try(body, {**env, variable.name: item})
                if isinstance(result, EvaluationError):
                    error = error or result
                elif result is decisive:
                    return decisive
            if error is not None:
                raise error
            return not decisive
        out: list[Value] = []
        for item in items:
            self.visit(node)
            result = self.eval(body, {**env, variable.name: item})
            if name == "map":
                out.append(result)
            elif result is True:
                out.append(item)
        return out

    def visit(self, node: Node) -> None:
        self.budget.visits += 1
        if self.budget.visits > MAX_VISITS:
            raise fail("PGX309", f"More than {MAX_VISITS} elements visited by macros.", node)


def equal(left: Value, right: Value) -> bool:
    """Equality of CEL values: numbers on one number line, lists and maps member by member."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(equal(left[k], right[k]) for k in left)
    return type(left) is type(right) and left == right


def compare(op: str, left: Value, right: Value) -> bool:
    assert not isinstance(left, list | dict | None) and not isinstance(right, list | dict | None)
    if isinstance(left, float | int) and isinstance(right, float | int):
        a: float | int = left
        b: float | int = right
        pairs = {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}
        return pairs[op]
    if isinstance(left, str) and isinstance(right, str):
        return {"<": left < right, "<=": left <= right, ">": left > right, ">=": left >= right}[op]
    assert isinstance(left, Timestamp | Duration) and isinstance(right, Timestamp | Duration)
    x, y = left.nanos, right.nanos
    return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[op]


_INT_TEXT = re.compile(r"-?[0-9]+")
_JSON_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


def to_int(value: Value, node: Call) -> Value:
    if isinstance(value, str):
        if _INT_TEXT.fullmatch(value) is None:
            raise fail("PGX305", f"{value!r} is not an integer.", node, actual=value)
        number = int(value)
    elif isinstance(value, float):
        if not (math.isfinite(value) and -(2.0**63) < value < 2.0**63):
            raise fail("PGX305", "The double is outside the range of int.", node)
        number = int(value)
    else:
        assert isinstance(value, int)
        number = value
    if not INT_MIN <= number <= INT_MAX:
        raise fail("PGX305", "The value is outside the range of int.", node)
    return number


def to_double(value: Value, node: Call) -> Value:
    if isinstance(value, str):
        if _JSON_NUMBER.fullmatch(value) is None:
            raise fail("PGX305", f"{value!r} is not a number.", node, actual=value)
        number = float(value)
        if not math.isfinite(number):
            raise fail("PGX305", f"{value!r} is outside the range of double.", node, actual=value)
        return number
    assert isinstance(value, int | float)
    return float(value)


def to_string(value: Value, node: Call) -> Value:
    del node
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format_double(value)
    if isinstance(value, int | str | Timestamp | Duration):
        return str(value)
    raise AssertionError("not a scalar")


def to_timestamp(value: Value, node: Call) -> Value:
    assert isinstance(value, str)
    try:
        return Timestamp.parse(value)
    except ValueRangeError as error:
        raise fail("PGX308", str(error), node, actual=value) from error


def to_duration(value: Value, node: Call) -> Value:
    assert isinstance(value, str)
    try:
        return Duration.parse(value)
    except ValueRangeError as error:
        raise fail("PGX308", str(error), node, actual=value) from error


def portable_regex(pattern: str) -> re.Pattern[str]:
    """Compile a pattern of the portable subset with the meaning RE2 gives it."""
    out: list[str] = []
    i = 0
    in_class = False
    while i < len(pattern):
        char = pattern[i]
        if char == "\\":
            out.append(pattern[i : i + 2])
            i += 2
            continue
        if in_class:
            in_class = char != "]"
        elif char == "[":
            in_class = True
        elif char == "$":
            char = r"\Z"  # in RE2, `$` matches only at the very end
        out.append(char)
        i += 1
    return re.compile("".join(out), re.ASCII)


# Conversion of the values of scopes and of results.


class BindingError(Exception):
    """A value of a scope that does not match its schema."""


def bind(value: Json, type_: Type, where: str = "") -> Value:
    """Convert a JSON value of a scope to a CEL value, according to its type."""
    if isinstance(type_, t.NullableT):
        return None if value is None else bind(value, type_.inner, where)
    if isinstance(type_, t.Untyped | t.ErrorT):
        return _plain(value)
    if isinstance(type_, t.EnumT):
        if not isinstance(value, str) or value not in type_.values:
            raise BindingError(f"{where}: {value!r} is not one of the allowed strings")
        return value
    if isinstance(type_, t.Prim):
        return _bind_prim(value, type_, where)
    if isinstance(type_, t.ListT):
        if not isinstance(value, list):
            raise BindingError(f"{where}: an array is required")
        return [bind(item, type_.elem, f"{where}/{i}") for i, item in enumerate(value)]
    if not isinstance(value, dict):
        raise BindingError(f"{where}: an object is required")
    if isinstance(type_, t.MapT):
        return {key: bind(item, type_.value, f"{where}/{key}") for key, item in value.items()}
    if isinstance(type_, t.UnionT):
        tag = value.get(type_.tag)
        for key, variant in type_.variants:
            if key == tag:
                return bind(value, variant, where)
        raise BindingError(f"{where}: {tag!r} is not a variant of the union")
    out: dict[str, Value] = {}
    for key, item in value.items():
        found = type_.get(key)
        if found is None:
            raise BindingError(f"{where}: the property {key!r} is not allowed")
        out[key] = bind(item, found.type, f"{where}/{key}")
    for key, found in type_.fields:
        if found.required and key not in value:
            raise BindingError(f"{where}: the property {key!r} is required")
    return out


def _bind_prim(value: Json, type_: t.Prim, where: str) -> Value:
    if type_ == t.BOOL and isinstance(value, bool):
        return value
    if type_ == t.STRING and isinstance(value, str):
        return value
    if type_ == t.NULL and value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise BindingError(f"{where}: a {type_.name} is required, not {value!r}")
    if type_ == t.INT:
        if isinstance(value, float) and not value.is_integer():
            raise BindingError(f"{where}: {value!r} is not an integer")
        number = int(value)
        if not INT_MIN <= number <= INT_MAX:
            raise BindingError(f"{where}: {value!r} is outside the range of int")
        return number
    if type_ == t.DOUBLE:
        number_f = float(value)
        if not math.isfinite(number_f):
            raise BindingError(f"{where}: {value!r} is not a finite double")
        return number_f
    raise BindingError(f"{where}: a {type_.name} is required, not {value!r}")


def _plain(value: Json) -> Value:
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


def to_json(value: Value, node: Node | None = None) -> Json:
    """Convert a CEL value to JSON."""
    if isinstance(value, Timestamp | Duration):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise fail("PGX307", "The result is not a finite number and cannot be JSON.", node)
    if isinstance(value, list):
        return [to_json(item, node) for item in value]
    if isinstance(value, dict):
        return {key: to_json(item, node) for key, item in value.items()}
    return value
