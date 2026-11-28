"""Facts about paths: a presence or null test authorises reading the path it tests, and no other."""

from __future__ import annotations

import pytest

from expressions.cel import api
from expressions.common.diagnostics import Json

INT: Json = {"type": "integer"}
NULLABLE_INT: Json = {"type": ["integer", "null"]}


def closed(properties: dict[str, Json], required: list[str]) -> Json:
    return {
        "type": "object",
        "properties": properties,
        "required": list[Json](required),
        "additionalProperties": False,
    }


SCHEMAS: dict[str, Json] = {
    "input": closed(
        {
            "a": closed({"b": INT, "c": NULLABLE_INT}, ["c"]),
            "a.b": INT,
            "a.c": NULLABLE_INT,
            "list": {"type": "array", "items": closed({"x": INT}, [])},
            "list[0]": closed({"x": INT}, []),
        },
        ["a", "a.c", "list", "list[0]"],
    )
}
VALUES: dict[str, Json] = {
    "input": {"a": {"b": 2, "c": 3}, "a.c": None, "list": [{"x": 1}], "list[0]": {}}
}


@pytest.mark.parametrize(
    "expression",
    [
        "input['a.b']",
        "has(input.a.b) ? input['a.b'] : 0",
        "has(input['a'].b) ? input['a.b'] : 0",
        "has(input['list[0]'].x) ? input.list[0].x : 0",
        "has(input.list[0].x) ? input['list[0]'].x : 0",
    ],
)
def test_a_presence_test_authorises_only_the_path_it_tests(expression: str) -> None:
    checked = api.check(expression, SCHEMAS)
    assert [d.code for d in checked.diagnostics] == ["PGX205"]


@pytest.mark.parametrize(
    "expression",
    [
        "input.a.c != null ? input['a.c'] + 1 : 0",
        "input['a.c'] != null ? input.a.c + 1 : 0",
    ],
)
def test_a_null_test_authorises_only_the_path_it_tests(expression: str) -> None:
    checked = api.check(expression, SCHEMAS)
    assert [d.code for d in checked.diagnostics] == ["PGX206"]


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("has(input.a.b) ? input.a.b : 0", 2),
        ("has(input['a'].b) ? input.a['b'] : 0", 2),
        ("has(input.list[0].x) ? input['list'][0].x : 0", 1),
        ("has(input['list[0]'].x) ? input['list[0]'].x : 0", 0),
        ("input.a.c != null ? input['a']['c'] + 1 : 0", 4),
        ("input['a.c'] != null ? input['a.c'] + 1 : 0", 0),
    ],
)
def test_a_test_authorises_the_same_path_however_it_is_written(
    expression: str, value: Json
) -> None:
    checked = api.check(expression, SCHEMAS)
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    outcome = api.run(checked, SCHEMAS, VALUES)
    assert outcome.error is None, outcome.error.message
    assert outcome.value == value


def test_the_path_of_an_optional_read_is_named_as_written_in_a_program() -> None:
    (found,) = api.check("input['a.b']", SCHEMAS).diagnostics
    assert found.actual == "input['a.b']"
    (found,) = api.check("input.a.b", SCHEMAS).diagnostics
    assert found.actual == "input.a.b"
