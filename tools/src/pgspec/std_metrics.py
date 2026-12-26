"""The deterministic metrics of the standard library, computed by their definitions.

The package `std` under library/ holds eight deterministic metrics, each a skill whose
remote implementation names the adapter `std/metric` and, in its configuration, the metric
whose definition the adapter computes (library/std/metrics.md). An eval case answers every
call of a metric from recorded data; for a metric of `std` the recorded answer must be the
one its definition gives for the record and the observation. This module computes the
definitions, with exact rational arithmetic, and loads the skills of the library so that a
case can be compared with them.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import cast

from jsonschema import FormatChecker
from referencing import Registry, Resource
from referencing._core import Resolver
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012, Schema, SchemaRegistry

from pgspec.api import schema_problems
from pgspec.config import LIBRARY_ROOT, YAML_SUFFIXES
from pgspec.digests import NoDigestError, canonical
from pgspec.documents import (
    DocumentError,
    JsonValue,
    json_equal,
    load_document,
    whole_number,
)
from pgspec.schemas import (
    SUPPORTED_FORMATS,
    ExactValidator,
    normalise_schema,
    validation_errors,
)

type Json = dict[str, JsonValue]

STD_SKILLS = f"{LIBRARY_ROOT}/std/skills/"
ADAPTER = "std/metric"
# A score is the exact value cut to this many decimal places toward zero.
PLACES = 6
METRICS = (
    "exact-match",
    "fuzzy-match",
    "schema-validity",
    "tool-correctness",
    "path-match",
    "latency",
    "tokens",
    "cost",
)


def _obj(value: JsonValue) -> Json:
    return value if isinstance(value, dict) else {}


def _count(value: JsonValue) -> int | None:
    """A non-negative integer of the data, or ``None`` for anything else."""
    return whole_number(value)


def _names(value: JsonValue) -> list[str] | None:
    """A list of strings of the data, or ``None`` for anything else."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return [item for item in value if isinstance(item, str)]


def _money(value: JsonValue) -> tuple[int, str] | None:
    """An amount of money of the data, or ``None`` for anything else."""
    money = _obj(value)
    amount, currency = _count(money.get("amount")), money.get("currency")
    if set(money) != {"amount", "currency"} or amount is None or not isinstance(currency, str):
        return None
    return amount, currency


def edit_distance(first: Sequence[object], second: Sequence[object]) -> int:
    """The Levenshtein distance: insertions, deletions and substitutions, each counting 1."""
    previous = list(range(len(second) + 1))
    for row, item in enumerate(first, start=1):
        current = [row]
        for column, other in enumerate(second, start=1):
            current.append(
                min(
                    previous[column] + 1,
                    current[column - 1] + 1,
                    previous[column - 1] + (item != other),
                )
            )
        previous = current
    return previous[-1]


def similarity(first: Sequence[object], second: Sequence[object]) -> Fraction:
    """One less the edit distance over the longer length; 1 when both are empty."""
    longest = max(len(first), len(second))
    if longest == 0:
        return Fraction(1)
    return 1 - Fraction(edit_distance(first, second), longest)


def within(measured: int, limit: int) -> Fraction:
    """The rule for limits: 1 within the limit, the limit over the measure beyond it."""
    return Fraction(1) if measured <= limit else Fraction(limit, measured)


def _text(value: JsonValue) -> str | None:
    """The text of a value: a string itself, anything else its canonical JSON, if it has one."""
    if isinstance(value, str):
        return value
    try:
        return canonical(value)
    except NoDigestError:
        return None


def _references_resolve(schema: dict[str, JsonValue]) -> bool:
    """Whether every reference at a schema position resolves to a schema inside ``schema``.

    The walk visits the places the dialect reads as schemas (`properties`, `items`, `$defs`
    and the others), not values such as `const` or `enum`. Every `$ref` and `$dynamicRef`
    met is looked up against the schema alone, whether or not validating an output would
    follow it. A reference is looked up and never followed, and a schema of the data is a
    tree (a document holds no node that contains itself), so a cycle of references, such as
    a recursive definition, cannot make the walk loop.
    """
    root: Resource[Schema] = Resource.from_contents(
        normalise_schema(schema), default_specification=DRAFT202012
    )
    base = root.id() or ""
    registry: SchemaRegistry = Registry[Schema]().with_resource(base, root).crawl()

    def walk(contents: Schema, outer: Resolver[Schema]) -> bool:
        if not isinstance(contents, Mapping):
            return True  # a boolean schema holds no reference
        resource = DRAFT202012.create_resource(contents)
        inner = outer.in_subresource(resource)
        for keyword in ("$ref", "$dynamicRef"):
            if keyword not in contents:
                continue
            try:
                # A string: the meta-schema has checked the schema before.
                target: object = inner.lookup(str(contents[keyword])).contents
            except (Unresolvable, ValueError):
                return False
            if not isinstance(target, bool) and schema_problems(cast("JsonValue", target)):
                return False
        return all(walk(sub.contents, inner) for sub in resource.subresources())

    return walk(root.contents, registry.resolver(base))


def _valid(schema: JsonValue, instance: JsonValue) -> bool:
    """Whether ``instance`` is valid against a schema that stands alone."""
    if not isinstance(schema, dict) or schema_problems(schema):
        return False
    if not _references_resolve(schema):
        return False
    validator = ExactValidator(
        normalise_schema(schema),
        registry=Registry(),
        format_checker=FormatChecker(formats=SUPPORTED_FORMATS),
    )
    try:
        return not validation_errors(validator, instance)
    except (Unresolvable, RecursionError):
        return False


def _expected_and_output(case: Json, observation: Json) -> tuple[JsonValue, JsonValue] | None:
    if "expected" not in case or "output" not in observation:
        return None
    return case["expected"], observation["output"]


def _exact_match(case: Json, observation: Json) -> Fraction:
    pair = _expected_and_output(case, observation)
    return Fraction(1) if pair is not None and json_equal(*pair) else Fraction(0)


def _fuzzy_match(case: Json, observation: Json) -> Fraction:
    pair = _expected_and_output(case, observation)
    if pair is None:
        return Fraction(0)
    expected, output = _text(pair[0]), _text(pair[1])
    if expected is None or output is None:
        return Fraction(0)
    # A Python string is a sequence of code points, never of UTF-16 code units.
    return similarity(expected, output)


def _schema_validity(case: Json, observation: Json) -> Fraction:
    metadata = _obj(case.get("metadata"))
    if "outputSchema" not in metadata or "output" not in observation:
        return Fraction(0)
    return Fraction(int(_valid(metadata["outputSchema"], observation["output"])))


@dataclass(frozen=True)
class _Expected:
    """An item of `expectedTools`: a skill, and the input a call of it must have, if any."""

    skill: str
    input: JsonValue = None
    with_input: bool = False

    def matches(self, call: Json) -> bool:
        """Whether a call of `toolCalls` is one this item expects."""
        if call.get("skill") != self.skill:
            return False
        return not self.with_input or ("input" in call and json_equal(call["input"], self.input))

    def same(self, other: "_Expected") -> bool:
        """Whether two items expect the same calls, so that a repeated item counts once."""
        if (self.skill, self.with_input) != (other.skill, other.with_input):
            return False
        return not self.with_input or json_equal(self.input, other.input)


def _expected_tools(value: JsonValue) -> list[_Expected] | None:
    """The distinct items of `expectedTools`, or ``None`` when it is not of the form: a list
    whose every item is a name of a skill or an object of exactly `skill`, a name, and
    `input`, any value."""
    if not isinstance(value, list):
        return None
    items: list[_Expected] = []
    for item in value:
        if isinstance(item, str):
            expected = _Expected(item)
        elif isinstance(item, dict) and set(item) == {"skill", "input"}:
            skill = item["skill"]
            if not isinstance(skill, str):
                return None
            expected = _Expected(skill, item["input"], with_input=True)
        else:
            return None
        if not any(expected.same(other) for other in items):
            items.append(expected)
    return items


def _tool_correctness(case: Json, observation: Json) -> Fraction:
    """The items expected that some call matches, over the items expected and the names of
    the skills of the calls that match no item: with names alone, the Jaccard index of the
    two sets of names."""
    expected = _expected_tools(_obj(case.get("metadata")).get("expectedTools"))
    if expected is None:
        return Fraction(0)
    raw = observation.get("toolCalls")
    calls = [_obj(call) for call in (raw if isinstance(raw, list) else [])]
    matched = sum(1 for item in expected if any(item.matches(call) for call in calls))
    unexpected = {
        str(call.get("skill")) for call in calls if not any(i.matches(call) for i in expected)
    }
    total = len(expected) + len(unexpected)
    return Fraction(1) if total == 0 else Fraction(matched, total)


def _path_match(case: Json, observation: Json) -> Fraction:
    expected = _names(_obj(case.get("metadata")).get("expectedPath"))
    path = _names(observation.get("path"))
    if expected is None or path is None:
        return Fraction(0)
    return similarity(expected, path)


def _latency(case: Json, observation: Json) -> Fraction:
    limit = _count(_obj(case.get("metadata")).get("latencyLimit"))
    measured = _count(observation.get("latency"))
    if limit is None or measured is None:
        return Fraction(0)
    return within(measured, limit)


def _tokens(case: Json, observation: Json) -> Fraction:
    limit = _count(_obj(case.get("metadata")).get("tokenLimit"))
    tokens = _obj(observation.get("tokens"))
    parts = [_count(tokens.get("input")), _count(tokens.get("output"))]
    if limit is None or None in parts:
        return Fraction(0)
    return within(sum(part or 0 for part in parts), limit)


def _cost(case: Json, observation: Json) -> Fraction:
    limit = _money(_obj(case.get("metadata")).get("costLimit"))
    cost = _money(observation.get("cost"))
    if limit is None or cost is None or limit[1] != cost[1]:
        return Fraction(0)
    return within(cost[0], limit[0])


_DEFINITIONS = {
    "exact-match": _exact_match,
    "fuzzy-match": _fuzzy_match,
    "schema-validity": _schema_validity,
    "tool-correctness": _tool_correctness,
    "path-match": _path_match,
    "latency": _latency,
    "tokens": _tokens,
    "cost": _cost,
}


def value(metric: str, case: Json, observation: Json) -> Fraction:
    """The exact value the definition of ``metric`` gives for a record and its observation."""
    return _DEFINITIONS[metric](case, observation)


def score(metric: str, case: Json, observation: Json) -> Decimal:
    """The score a metric of `std` answers with: the value cut to six places toward zero."""
    exact = value(metric, case, observation)
    return Decimal(exact.numerator * 10**PLACES // exact.denominator).scaleb(-PLACES)


def score_text(number: Decimal) -> str:
    """The score as a decimal without a trailing zero, as a case writes it."""
    text = f"{number:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


# ------------------------------------------------------------------ the library


@dataclass
class Library:
    """The metric skills of `std` by name and version, and why they could not all be read."""

    skills: dict[tuple[str, str], Json] = field(default_factory=dict[tuple[str, str], Json])
    problems: list[str] = field(default_factory=list[str])


def is_standard(skill: Json) -> bool:
    """Whether a skill is computed by the adapter of `std`, and so is a metric of `std`."""
    implementation = _obj(_obj(skill.get("spec")).get("implementation"))
    return implementation.get("adapter") == ADAPTER


def metric_of(skill: Json) -> str | None:
    """The metric whose definition a skill of `std` names, when it is one of the eight."""
    implementation = _obj(_obj(skill.get("spec")).get("implementation"))
    metric = _obj(implementation.get("configuration")).get("metric")
    return metric if isinstance(metric, str) and metric in _DEFINITIONS else None


def load_library(root: Path, files: list[str]) -> Library:
    """Read the metric skills of `std`; a library without all eight is a problem."""
    library = Library()
    for path in sorted(f for f in files if f.startswith(STD_SKILLS) and f.endswith(YAML_SUFFIXES)):
        try:
            skill = _obj(load_document(root / path))
        except DocumentError as error:
            library.problems.append(f"{path} cannot be read: {error.finding(path).message}")
            continue
        metadata = _obj(skill.get("metadata"))
        if not is_standard(skill) or metric_of(skill) != metadata.get("name"):
            library.problems.append(f"{path} is not a metric of std computed by {ADAPTER}")
            continue
        library.skills[(str(metadata.get("name")), str(metadata.get("version")))] = skill
    missing = sorted(set(METRICS) - {name for name, _version in library.skills})
    if missing:
        library.problems.append(f"the standard library under {STD_SKILLS} lacks {missing}")
    return library
