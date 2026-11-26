"""Cross-check of the CEL prototype against two CEL libraries for Python.

Every expression of the table in `test_cel_cases.py` that evaluates to a value is also evaluated
by cel-python and by common-expression-language with the same values. Where a library disagrees,
the disagreement is recorded here with its reason; the test fails if a disagreement appears or
disappears, so the list stays exact.
"""

from __future__ import annotations

import pytest

from expressions.common import reference
from expressions.common.diagnostics import Json
from expressions.common.jsonequal import json_equal
from expressions.tests.fixtures import SCHEMAS, VALUES
from expressions.tests.test_cel_cases import VALUES_CASES

PYTHON = "cel-python"
RUST = "common-expression-language"

# (expression, library) -> why the library gives another value or fails.
KNOWN_DIVERGENCES: dict[tuple[str, str], str] = {
    ("'\\u00e9'.size()", RUST): "size() counts UTF-8 bytes, not code points as CEL requires",
    ("'héllo'.size()", RUST): "size() counts UTF-8 bytes, not code points as CEL requires",
    ("input.totalCents == 12500.0", PYTHON): "no int == double, which CEL defines at run time",
    ("1 == 1.0", PYTHON): "no int == double, which CEL defines at run time",
    ("2 < 2.5", PYTHON): "no int < double, which CEL defines at run time",
    ("string(true)", PYTHON): "string(bool) returns the bool",
    ("string(true)", RUST): "no string(bool)",
    ("string(100.0)", PYTHON): "writes 100.0; CEL leaves the notation of doubles open",
    ("string(1e21)", RUST): "writes all digits; CEL leaves the notation of doubles open",
    ("string(0.000001)", PYTHON): "writes 1e-06; CEL leaves the notation of doubles open",
    ("string(0.0000001)", PYTHON): "writes 1e-07; CEL leaves the notation of doubles open",
    ("string(0.0000001)", RUST): "writes 0.0000001; CEL leaves the notation of doubles open",
    (
        "string(timestamp(input.createdAt) - duration('1h30m'))",
        RUST,
    ): "writes the offset +00:00 instead of Z",
    ("string(duration('90m'))", RUST): "writes 1h30m0s instead of 5400s",
    ("-duration('1h')", RUST): "no negation of a duration",
    (
        "string(timestamp('2026-03-01T09:30:00.120Z'))",
        PYTHON,
    ): "drops the fractional seconds",
    (
        "string(timestamp('2026-03-01T09:30:00.120Z'))",
        RUST,
    ): "writes the offset +00:00 instead of Z",
    ("matches(input.id, '[0-9]')", RUST): "no global matches(string, string)",
    (
        "[0, 1].exists(x, 1 / x == 1)",
        RUST,
    ): "an error in one predicate is not absorbed by a true one, as CEL requires",
}

CASES = [(expression, value) for expression, value, _ in VALUES_CASES]

# CEL leaves the order in which a macro visits the keys of a map open; the profile fixes it to
# ascending order, and common-expression-language visits them in an order that varies from run
# to run. These results are compared without regard to order.
UNORDERED = frozenset({"state.rates.map(k, k)", "state.rates.filter(k, state.rates[k] > 1.0)"})


def _agrees(library: str, expression: str, value: Json) -> bool:
    values = reference.bound_values(SCHEMAS, VALUES)
    try:
        found = reference.evaluate(library, expression, values)
    except Exception:  # any failure of the library is a disagreement
        return False
    if expression in UNORDERED and isinstance(found, list) and isinstance(value, list):
        return sorted(map(str, found)) == sorted(map(str, value))
    return json_equal(found, value)


@pytest.mark.parametrize("library", reference.LIBRARIES)
@pytest.mark.parametrize(("expression", "value"), CASES)
def test_library_agrees_with_the_prototype(expression: str, value: Json, library: str) -> None:
    expected_to_agree = (expression, library) not in KNOWN_DIVERGENCES
    assert _agrees(library, expression, value) == expected_to_agree


def test_known_divergences_are_in_the_table() -> None:
    expressions = {expression for expression, _ in CASES}
    assert {expression for expression, _ in KNOWN_DIVERGENCES} <= expressions


def test_libraries_find_type_errors_only_when_they_run() -> None:
    # Neither library checks an expression against the schemas of its variables before it runs.
    # The comparison of a number with a string, a static error of the profile, is an error of
    # evaluation in cel-python and evaluates to false in common-expression-language.
    values: dict[str, Json] = {"input": {"totalCents": 100}}
    with pytest.raises(Exception, match="no matching overload"):
        reference.evaluate(PYTHON, "input.totalCents == '100'", values)
    assert reference.evaluate(RUST, "input.totalCents == '100'", values) is False
