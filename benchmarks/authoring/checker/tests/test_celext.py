"""Evaluating the functions of the extension libraries."""

from __future__ import annotations

from typing import Any

import pytest

from authoring_checker.languages import ExpressionError, language

SCHEMAS: Any = {
    "input": {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "integer"}}},
        "required": ["items"],
        "additionalProperties": False,
    }
}


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("${ 'aBc-É'.lowerAscii() }", "abc-É"),
        ("${ 'aBc-é'.upperAscii() }", "ABC-é"),
        ("${ input.items.slice(1, 3) }", [20, 30]),
        ("${ input.items.slice(0, 0) }", []),
        ("${ [2, 1, 2].distinct() }", [2, 1]),
        ("${ math.greatest(input.items) }", 30),
        ("${ math.least(4, 2, 9) }", 2),
        ("${ math.greatest(1.5, 2.5) }", 2.5),
    ],
)
def test_values(expression: str, value: object) -> None:
    cel = language("cel")
    checked = cel.check(expression, SCHEMAS)
    assert checked.diagnostics == []
    assert cel.evaluate(checked, SCHEMAS, {"input": {"items": [10, 20, 30]}}) == value


@pytest.mark.parametrize(
    ("expression", "items", "code"),
    [
        ("${ input.items.slice(0, 4) }", [1], "PGX303"),
        ("${ input.items.slice(-1, 0) }", [1], "PGX303"),
        ("${ input.items.slice(1, 0) }", [1], "PGX310"),
        ("${ math.greatest(input.items) }", [], "PGX310"),
    ],
)
def test_errors(expression: str, items: list[int], code: str) -> None:
    cel = language("cel")
    checked = cel.check(expression, SCHEMAS)
    assert checked.diagnostics == []
    with pytest.raises(ExpressionError, match=code):
        values: Any = {"input": {"items": items}}
        cel.evaluate(checked, SCHEMAS, values)
