"""Instances of profile schemas: a validator with the profile's meaning, and generators.

`valid(instance, schema, root)` decides validity as the profile defines it: numbers are
exact decimals, `pattern` has the meaning of the portable subset, and the recognised
formats are asserted. A general JSON Schema validator differs on each of these points,
so the property tests use this one.

`strategy(schema, root)` is a Hypothesis strategy for instances of a profile schema. String
patterns are sampled from their automaton, so that every generated string satisfies
pattern and length together.
"""

from __future__ import annotations

import datetime
import ipaddress
import math
import operator
import re
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from functools import cache
from typing import cast

from hypothesis import strategies as st

import automata
import regex_subset
from profile_lint import Schema, as_list, as_schema, declared_types, resolve_local

type Json = bool | int | float | Decimal | str | list[Json] | dict[str, Json] | None

# --- numbers ----------------------------------------------------------------------------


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


def exact_decimal(value: Fraction) -> Decimal | None:
    """The decimal with exactly this value, or None when its expansion does not end.

    Built from its digits, so the precision of the `decimal` context plays no part."""
    twos = fives = 0
    rest = value.denominator
    while rest % 2 == 0:
        rest, twos = rest // 2, twos + 1
    while rest % 5 == 0:
        rest, fives = rest // 5, fives + 1
    if rest != 1:
        return None
    places = max(twos, fives)
    digits = abs(value.numerator) * 10**places // value.denominator
    return Decimal((int(value < 0), tuple(int(d) for d in str(digits)), -places))


def is_number(value: object) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def is_integer(value: object) -> bool:
    return is_number(value) and exact(value).denominator == 1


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


# --- formats ----------------------------------------------------------------------------

_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\Z", re.ASCII)
_TIME = re.compile(r"^(\d{2}):(\d{2}):(\d{2})(\.\d+)?([Zz]|[+-](\d{2}):(\d{2}))\Z", re.ASCII)
_DUR_TIME = r"T(?:\d+H(?:\d+M(?:\d+S)?)?|\d+M(?:\d+S)?|\d+S)"
_DUR_DATE = r"(?:\d+Y(?:\d+M(?:\d+D)?)?|\d+M(?:\d+D)?|\d+D)"
_DURATION = re.compile(rf"^P(?:\d+W|{_DUR_DATE}(?:{_DUR_TIME})?|{_DUR_TIME})\Z", re.ASCII)
_ATEXT = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_EMAIL = re.compile(rf"^{_ATEXT}(?:\.{_ATEXT})*@{_LABEL}(?:\.{_LABEL})+\Z", re.ASCII)
_HOSTNAME = re.compile(rf"^{_LABEL}(?:\.{_LABEL})*\Z", re.ASCII)
_URI = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:[!#$%&'()*+,/:;=?@\[\]A-Za-z0-9._~-]*\Z", re.ASCII)
_UUID = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\Z", re.ASCII)


def _date(text: str) -> bool:
    match = _DATE.match(text)
    if not match:
        return False
    try:
        datetime.date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:
        return False
    return True


def _time(text: str) -> bool:
    match = _TIME.match(text)
    if not match:
        return False
    hour, minute, second = int(match[1]), int(match[2]), int(match[3])
    if hour > 23 or minute > 59 or second > 60:
        return False
    return match[6] is None or (int(match[6]) <= 23 and int(match[7]) <= 59)


def _date_time(text: str) -> bool:
    for separator in ("T", "t"):
        if separator in text:
            day, _, time = text.partition(separator)
            return _date(day) and _time(time)
    return False


def _ip(version: int) -> Callable[[str], bool]:
    def check(text: str) -> bool:
        try:
            address = ipaddress.ip_address(text)
        except ValueError:
            return False
        return address.version == version

    return check


FORMAT_CHECKS: dict[str, Callable[[str], bool]] = {
    "date": _date,
    "time": _time,
    "date-time": _date_time,
    "duration": lambda t: bool(_DURATION.match(t)),
    "email": lambda t: bool(_EMAIL.match(t)) and len(t) <= 254,
    "uri": lambda t: bool(_URI.match(t)),
    "uuid": lambda t: bool(_UUID.match(t)),
    "ipv4": _ip(4),
    "ipv6": _ip(6),
    "hostname": lambda t: bool(_HOSTNAME.match(t)) and len(t) <= 253,
}


@cache
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(regex_subset.to_python(pattern))


def pattern_matches(pattern: str, text: str) -> bool:
    return _compiled(pattern).search(text) is not None


# --- validation -------------------------------------------------------------------------


def _type_ok(name: str, value: object) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "number":
        return is_number(value)
    if name == "integer":
        return is_integer(value)
    if name == "array":
        return isinstance(value, list)
    return isinstance(value, dict)


MAX_VALIDATION_DEPTH = 200


class TooDeepError(Exception):
    """Validation went deeper than `MAX_VALIDATION_DEPTH`; it has no answer."""


def valid(instance: object, schema: object, root: object, depth: int = 0) -> bool:
    """Whether the instance is valid against the profile schema.

    A chain of references is followed to its end, whatever its length; a reference that
    does not resolve, or a cycle of references that names no schema, accepts nothing.
    Nesting deeper than `MAX_VALIDATION_DEPTH` raises `TooDeepError` rather than guess."""
    if depth > MAX_VALIDATION_DEPTH:
        msg = f"validation is nested deeper than {MAX_VALIDATION_DEPTH} levels"
        raise TooDeepError(msg)
    node = as_schema(schema)
    seen: set[str] = set()
    while node is not None and isinstance(node.get("$ref"), str):
        ref = cast("str", node["$ref"])
        if ref in seen:
            return False
        seen.add(ref)
        node = as_schema(resolve_local(root, ref))
    if node is None:
        return False
    for key in ("anyOf", "oneOf"):
        branches = as_list(node.get(key))
        if branches is not None:
            matched = sum(valid(instance, b, root, depth + 1) for b in branches)
            return matched == 1 if key == "oneOf" else matched >= 1
    types = declared_types(node)
    if types is not None and not any(_type_ok(t, instance) for t in types):
        return False
    if "const" in node and not json_equal(instance, node["const"]):
        return False
    enum = as_list(node.get("enum"))
    if enum is not None and not any(json_equal(instance, v) for v in enum):
        return False
    if isinstance(instance, str):
        return _string_ok(instance, node)
    if is_number(instance):
        return _number_ok(instance, node)
    if isinstance(instance, list):
        return _array_ok(cast("list[object]", instance), node, root, depth)
    if isinstance(instance, dict):
        return _object_ok(cast("dict[str, object]", instance), node, root, depth)
    return True


def _string_ok(text: str, node: Schema) -> bool:
    length = len(text)
    if length < node.get("minLength", 0):
        return False
    if "maxLength" in node and length > node["maxLength"]:
        return False
    if "pattern" in node and not pattern_matches(node["pattern"], text):
        return False
    return "format" not in node or bool(FORMAT_CHECKS[node["format"]](text))


def _number_ok(value: object, node: Schema) -> bool:
    x = exact(value)
    checks: tuple[tuple[str, Callable[[Fraction, Fraction], bool]], ...] = (
        ("minimum", operator.ge),
        ("maximum", operator.le),
        ("exclusiveMinimum", operator.gt),
        ("exclusiveMaximum", operator.lt),
    )
    for key, check in checks:
        if key in node and not check(x, exact(node[key])):
            return False
    if "multipleOf" in node:
        step = exact(node["multipleOf"])
        if (x / step).denominator != 1:
            return False
    return True


def _array_ok(items: list[object], node: Schema, root: object, depth: int) -> bool:
    if len(items) < node.get("minItems", 0):
        return False
    if "maxItems" in node and len(items) > node["maxItems"]:
        return False
    prefix = as_list(node.get("prefixItems")) or []
    rest = node.get("items", {})
    for index, item in enumerate(items):
        schema = prefix[index] if index < len(prefix) else rest
        if schema is False or not valid(item, schema, root, depth + 1):
            return False
    if node.get("uniqueItems"):
        for i, a in enumerate(items):
            if any(json_equal(a, b) for b in items[i + 1 :]):
                return False
    return True


def _object_ok(value: dict[str, object], node: Schema, root: object, depth: int) -> bool:
    properties = as_schema(node.get("properties")) or {}
    for name in as_list(node.get("required")) or []:
        if name not in value:
            return False
    extra = node.get("additionalProperties", True)
    keys = as_schema(node.get("propertyNames"))
    for name, member in value.items():
        if keys is not None and not _string_ok(name, keys):
            return False
        if name in properties:
            if not valid(member, properties[name], root, depth + 1):
                return False
        elif extra is False or (extra is not True and not valid(member, extra, root, depth + 1)):
            return False
    return True


# --- generation -------------------------------------------------------------------------

MAX_DEPTH = 8
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz_-0123456789AZé "

_JSON: st.SearchStrategy[Json] = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-1000, 1000)
    | st.floats(allow_nan=False, allow_infinity=False, width=32)
    | st.text(max_size=5),
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=3), inner, max_size=3)
    ),
    max_leaves=5,
)


def strategy(schema: object, root: object, depth: int = 0) -> st.SearchStrategy[Json]:
    """Instances of a profile schema."""
    node = as_schema(schema)
    if node is None:
        return st.nothing()
    if "$ref" in node:
        target = resolve_local(root, cast("str", node["$ref"]))
        return st.deferred(lambda: strategy(target, root, depth + 1))
    for key in ("anyOf", "oneOf"):
        branches = as_list(node.get(key))
        if branches is not None:
            options = [strategy(b, root, depth) for b in branches]
            if depth >= MAX_DEPTH:
                options = [
                    o for b, o in zip(branches, options, strict=True) if _shallow(b)
                ] or options
            return st.one_of(options)
    values = _values(node)
    if values is not None:
        return st.sampled_from(values).filter(lambda v: valid(v, node, root))
    types = declared_types(node)
    if types is None:
        return _JSON
    options = [_typed(t, node, root, depth) for t in types]
    if depth >= MAX_DEPTH and "null" in types:
        return st.none()
    return st.one_of(options)


def _shallow(branch: object) -> bool:
    node = as_schema(branch)
    return node is not None and "$ref" not in node and declared_types(node) in (["null"], None)


def _values(node: Schema) -> list[Json] | None:
    if "const" in node:
        return [cast("Json", node["const"])]
    enum = as_list(node.get("enum"))
    return cast("list[Json]", enum) if enum is not None else None


def _typed(name: str, node: Schema, root: object, depth: int) -> st.SearchStrategy[Json]:
    if name == "null":
        return st.none()
    if name == "boolean":
        return st.booleans()
    if name == "string":
        return cast("st.SearchStrategy[Json]", string_strategy(node))
    if name in ("number", "integer"):
        return cast("st.SearchStrategy[Json]", number_strategy(node, integer=name == "integer"))
    if name == "array":
        return _array(node, root, depth)
    return _object(node, root, depth)


def string_strategy(node: Schema) -> st.SearchStrategy[str]:
    """Strings of a string schema: from its format, or from the automaton of its pattern."""
    fmt = node.get("format")
    if fmt is not None:
        return _format(cast("str", fmt)).filter(lambda s: _string_ok(s, node))
    language = automata.StringLanguage(
        node.get("pattern"), node.get("minLength", 0), node.get("maxLength")
    )
    return _walk(language)


def _walk(language: automata.StringLanguage) -> st.SearchStrategy[str]:
    """Random walks through the automaton that end in an accepting state."""
    automaton = automata.Pattern(language.pattern)
    parts = automata.cells(automaton.boundaries())
    letters = [low for low, _high in parts]
    slack = 8
    limit = language.max_length

    lengths = (
        st.integers(language.min_length, limit)
        if limit is not None
        else st.integers(language.min_length, language.min_length + slack)
        | st.integers(language.min_length, language.min_length + 20 * slack)
    )

    @st.composite
    def walk(draw: st.DrawFn) -> str:
        wanted = draw(lengths)
        states = automaton.initial()
        chars: list[str] = []
        while True:
            length = len(chars)
            accepting = automaton.accepts(states, first=not chars) and length >= language.min_length
            if limit is not None and length >= limit:
                return "".join(chars)
            budget = (limit if limit is not None else wanted + slack) - length - 1
            options: list[tuple[int, int, frozenset[int]]] = []
            nearest: tuple[int, tuple[int, int, frozenset[int]]] | None = None
            for low, high in parts:
                nxt = automaton.step(states, low)
                if not nxt:
                    continue
                distance = automaton.distance(nxt, letters)
                if distance <= max(budget, 0):
                    options.append((low, high, nxt))
                if distance < automata.UNREACHABLE and (nearest is None or distance < nearest[0]):
                    nearest = (distance, (low, high, nxt))
            if accepting and (not options or length >= wanted):
                return "".join(chars)
            if not options:
                if nearest is None:
                    return "".join(chars)
                options = [nearest[1]]
            low, high, nxt = draw(st.sampled_from(options))
            code = draw(st.integers(low, min(high, low + 200)))
            if 0xD800 <= code <= 0xDFFF:
                code = low
            chars.append(chr(code))
            states = nxt

    def ok(text: str) -> bool:
        if len(text) < language.min_length or (limit is not None and len(text) > limit):
            return False
        return _language_ok(language, text)

    return walk().filter(ok)


def _language_ok(language: automata.StringLanguage, text: str) -> bool:
    return language.pattern is None or pattern_matches(language.pattern, text)


def _format(name: str) -> st.SearchStrategy[str]:
    dates = st.dates(datetime.date(1, 1, 1), datetime.date(9999, 12, 31))
    times = st.times().map(lambda t: t.replace(microsecond=0))
    # Z first and most often: emitters commonly add a pattern that accepts only Z.
    offsets = st.sampled_from(["Z", "Z", "Z", "Z", "+00:00", "+05:30", "-08:00", "z"])
    label = st.from_regex(r"\A[a-z][a-z0-9]{0,6}\Z")
    strategies: dict[str, st.SearchStrategy[str]] = {
        "date": dates.map(lambda d: d.isoformat()),
        "time": st.tuples(times, offsets).map(lambda p: p[0].isoformat() + p[1]),
        "date-time": st.tuples(dates, times, offsets).map(
            lambda p: f"{p[0].isoformat()}T{p[1].isoformat()}{p[2]}"
        ),
        "duration": st.sampled_from(["P1D", "PT1H", "P1Y2M3DT4H5M6S", "P3W", "PT0S"]),
        "email": st.tuples(label, label, label).map(lambda p: f"{p[0]}@{p[1]}.{p[2]}"),
        "uri": st.tuples(st.sampled_from(["https", "urn", "mailto"]), label).map(
            lambda p: f"{p[0]}:{p[1]}"
        ),
        "uuid": st.uuids().map(str),
        "ipv4": st.ip_addresses(v=4).map(str),
        "ipv6": st.ip_addresses(v=6).map(str),
        "hostname": st.lists(label, min_size=1, max_size=3).map(".".join),
    }
    return strategies[name]


def number_strategy(node: Schema, *, integer: bool) -> st.SearchStrategy[int | float | Decimal]:
    """Numbers within the bounds and step of a number schema."""
    low = _bound(node, "minimum", "exclusiveMinimum", lower=True)
    high = _bound(node, "maximum", "exclusiveMaximum", lower=False)
    step = exact(node["multipleOf"]) if "multipleOf" in node else None
    if integer:
        step = _lcm(step, Fraction(1)) if step is not None else Fraction(1)
    if step is not None:
        k_low = math.ceil(low / step) if low is not None else None
        k_high = math.floor(high / step) if high is not None else None
        if (
            low is not None
            and k_low is not None
            and k_low * step == low
            and _exclusive(node, lower=True)
        ):
            k_low += 1
        if (
            high is not None
            and k_high is not None
            and k_high * step == high
            and _exclusive(node, lower=False)
        ):
            k_high -= 1
        if k_low is not None and k_high is not None and k_low > k_high:
            return st.nothing()  # the schema has no number
        return st.integers(k_low, k_high).map(lambda k: _as_json_number(k * step))
    if low is not None and low == high:
        # One number at most, which a float may not hold: draw it exactly.
        if _exclusive(node, lower=True) or _exclusive(node, lower=False):
            return st.nothing()
        return st.just(_as_json_number(low))
    floats = st.floats(
        min_value=float(low) if low is not None else -1e6,
        max_value=float(high) if high is not None else 1e6,
        exclude_min=_exclusive(node, lower=True),
        exclude_max=_exclusive(node, lower=False),
        allow_nan=False,
        allow_infinity=False,
    )
    return cast("st.SearchStrategy[int | float | Decimal]", floats).filter(
        lambda x: _number_ok(x, node)
    )


def _lcm(a: Fraction, b: Fraction) -> Fraction:
    return Fraction(math.lcm(a.numerator, b.numerator), math.gcd(a.denominator, b.denominator))


def _bound(node: Schema, inclusive: str, exclusive: str, *, lower: bool) -> Fraction | None:
    values = [exact(node[k]) for k in (inclusive, exclusive) if k in node]
    if not values:
        return None
    return max(values) if lower else min(values)


def _exclusive(node: Schema, *, lower: bool) -> bool:
    """Whether the effective bound on that side is exclusive."""
    inclusive, exclusive = (
        ("minimum", "exclusiveMinimum") if lower else ("maximum", "exclusiveMaximum")
    )
    if exclusive not in node:
        return False
    if inclusive not in node:
        return True
    a, b = exact(node[exclusive]), exact(node[inclusive])
    return a >= b if lower else a <= b


def _as_json_number(value: Fraction) -> int | float | Decimal:
    """The number as an int, as a float when one holds it exactly, else as a decimal."""
    if value.denominator == 1:
        return int(value)
    number = float(value)
    if exact(number) != value:
        decimal = exact_decimal(value)
        return number if decimal is None else decimal
    return number


def _array(node: Schema, root: object, depth: int) -> st.SearchStrategy[Json]:
    prefix = as_list(node.get("prefixItems")) or []
    rest = node.get("items", {})
    low = cast("int", node.get("minItems", 0))
    high = cast("int | None", node.get("maxItems"))
    if rest is False:
        high = len(prefix) if high is None else min(high, len(prefix))
    if high is None:
        high = max(low, len(prefix)) + (0 if depth >= MAX_DEPTH else 3)
    if depth >= MAX_DEPTH:
        high = max(low, min(high, len(prefix)))

    @st.composite
    def build(draw: st.DrawFn) -> Json:
        size = draw(st.integers(low, high))
        out: list[Json] = []
        for index in range(size):
            schema = prefix[index] if index < len(prefix) else rest
            out.append(draw(strategy(schema, root, depth + 1)))
        return out

    unique = bool(node.get("uniqueItems"))
    return build().filter(lambda v: not unique or valid(v, node, root))


def _object(node: Schema, root: object, depth: int) -> st.SearchStrategy[Json]:
    properties = as_schema(node.get("properties")) or {}
    required = set(cast("list[str]", as_list(node.get("required")) or []))
    extra = node.get("additionalProperties", True)
    keys = as_schema(node.get("propertyNames"))

    @st.composite
    def build(draw: st.DrawFn) -> Json:
        out: dict[str, Json] = {}
        for name, schema in properties.items():
            if name in required or (depth < MAX_DEPTH and draw(st.booleans())):
                out[name] = draw(strategy(schema, root, depth + 1))
        if extra is not False and depth < MAX_DEPTH:
            names = string_strategy(keys) if keys is not None else st.text(NAME_CHARS, max_size=6)
            value = _JSON if extra is True else strategy(extra, root, depth + 1)
            for name, member in draw(st.dictionaries(names, value, max_size=3)).items():
                if name not in properties:
                    out[name] = member
        return out

    return build()
