"""Reading fields of tagged unions, and narrowing them by tests of the tag."""

from __future__ import annotations

from itertools import permutations

import pytest

from expressions.cel import api
from expressions.common.diagnostics import Json


def variant(tag: str, fields: dict[str, Json]) -> Json:
    properties: dict[str, Json] = {"kind": {"type": "string", "const": tag}, **fields}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def union(*variants: Json) -> Json:
    return {"anyOf": list(variants)}


VALUE_TYPES: dict[str, Json] = {
    "a": {"type": "string"},
    "b": {"type": "boolean"},
    "c": {"type": "integer"},
}
SAMPLES: dict[str, Json] = {"a": "bad", "b": True, "c": 1}


@pytest.mark.parametrize("order", list(permutations("abc")), ids="".join)
def test_a_common_field_of_incompatible_types_is_an_error_in_every_order(
    order: tuple[str, ...],
) -> None:
    schema = union(*(variant(tag, {"value": VALUE_TYPES[tag]}) for tag in order))
    checked = api.check("input.value + 1", {"input": schema})
    assert [d.code for d in checked.diagnostics] == ["PGX208"]
    assert (checked.diagnostics[0].start, checked.diagnostics[0].end) == (0, len("input.value"))


@pytest.mark.parametrize("order", list(permutations("abcd")), ids="".join)
def test_one_incompatible_variant_among_compatible_ones_is_an_error(
    order: tuple[str, ...],
) -> None:
    types: dict[str, Json] = {**VALUE_TYPES, "a": {"type": "integer"}, "d": {"type": "string"}}
    schema = union(*(variant(tag, {"value": types[tag]}) for tag in order))
    checked = api.check("input.value", {"input": schema})
    assert [d.code for d in checked.diagnostics] == ["PGX208"]


def test_a_common_field_of_compatible_types_is_read() -> None:
    schema = union(
        variant("a", {"value": {"type": "string", "enum": ["x"]}}),
        variant("b", {"value": {"type": "string", "enum": ["y"]}}),
        variant("c", {"value": {"type": "string"}}),
    )
    checked = api.check("input.value + '!'", {"input": schema})
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    outcome = api.run(checked, {"input": schema}, {"input": {"kind": "b", "value": "y"}})
    assert outcome.value == "y!"


@pytest.mark.parametrize("tag", "abc")
def test_the_reported_expression_is_not_accepted_for_any_variant(tag: str) -> None:
    # Accepted, the expression would add 1 to a string or a boolean when it runs.
    schema = union(*(variant(t, {"value": VALUE_TYPES[t]}) for t in "abc"))
    narrowed = api.check(f"input.kind == '{tag}' ? input.value : 0", {"input": schema})
    assert narrowed.ok == (tag == "c"), [(d.code, d.message) for d in narrowed.diagnostics]


ONLY: Json = union(
    variant("a", {"onlyA": {"type": "integer"}}),
    variant("b", {"onlyB": {"type": "integer"}}),
)
ONLY_SCHEMAS: dict[str, Json] = {
    "input": ONLY,
    "state": {
        "type": "object",
        "properties": {"kinds": {"type": "array", "items": {"type": "string"}}},
        "required": ["kinds"],
        "additionalProperties": False,
    },
}


@pytest.mark.parametrize(
    "expression",
    [
        "input.kind in ['a', input.kind] ? input.onlyA : 0",
        "input.kind in [input.kind, 'a'] ? input.onlyA : 0",
        "input.kind in ['a', 'a' + ''] ? input.onlyA : 0",
        "input.kind in state.kinds ? input.onlyA : 0",
        "input.kind in ['a'] + state.kinds ? input.onlyA : 0",
    ],
)
def test_a_membership_test_with_a_computed_element_does_not_narrow(expression: str) -> None:
    checked = api.check(expression, ONLY_SCHEMAS)
    assert [d.code for d in checked.diagnostics] == ["PGX209"]


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("input.kind in ['a'] ? input.onlyA : 0", 0),
        ("input.kind in ['b'] ? input.onlyB : 0", 1),
        ("input.kind in ['a', \"a\"] ? input.onlyA : 0", 0),
    ],
)
def test_a_membership_test_with_literal_elements_narrows(expression: str, value: Json) -> None:
    checked = api.check(expression, ONLY_SCHEMAS)
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    values: dict[str, Json] = {"input": {"kind": "b", "onlyB": 1}, "state": {"kinds": ["a"]}}
    outcome = api.run(checked, ONLY_SCHEMAS, values)
    assert outcome.error is None, outcome.error.message
    assert outcome.value == value
