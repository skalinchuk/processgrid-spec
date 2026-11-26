"""Each normalisation rule: what it rewrites, into what, and that the meaning is kept."""

from __future__ import annotations

from typing import Any, cast

import pytest
from jsonschema import Draft7Validator, Draft202012Validator

import profile_lint
from canonical import load_json
from normalise import REJECTIONS, RULES, normalise
from shapes import EMITTERS, HERE

S = "https://json-schema.org/draft/2020-12/schema"

# rule: (input, expected output, instances whose validity must not change)
CASES: dict[str, tuple[dict[str, Any], dict[str, Any], list[object]]] = {
    "explicit-open-object": (
        {"type": "object", "properties": {"a": {"type": "string"}}},
        {"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": True},
        [{}, {"a": "x"}, {"a": 1}, {"b": 2}],
    ),
    "empty-additional-properties": (
        {"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": {}},
        {"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": True},
        [{"a": "x", "b": [1]}, {"a": 2}],
    ),
    "match-all-pattern-properties": (
        {"type": "object", "patternProperties": {".*": {"type": "integer"}}},
        {"type": "object", "additionalProperties": {"type": "integer"}},
        [{}, {"a": 1}, {"a": "x"}, {"a\nb": "x"}],
    ),
    "draft7-tuple": (
        {"type": "array", "items": [{"type": "string"}], "additionalItems": False},
        {"type": "array", "prefixItems": [{"type": "string"}], "items": False},
        [[], ["a"], ["a", "b"], [1]],
    ),
    "root-self-reference": (
        {"type": "object", "properties": {"next": {"$ref": "#"}}, "additionalProperties": False},
        {
            "$defs": {
                "Root": {
                    "type": "object",
                    "properties": {"next": {"$ref": "#/$defs/Root"}},
                    "additionalProperties": False,
                }
            },
            "$ref": "#/$defs/Root",
        },
        [{}, {"next": {}}, {"next": {"next": 1}}, {"other": 1}],
    ),
    "id-reference": (
        {
            "$defs": {
                "Node": {
                    "$id": "Node",
                    "type": "array",
                    "items": {"$ref": "Node"},
                }
            },
            "$ref": "Node",
        },
        {
            "$defs": {"Node": {"type": "array", "items": {"$ref": "#/$defs/Node"}}},
            "$ref": "#/$defs/Node",
        },
        [[], [[]], [[1]]],
    ),
    "definition-name": (
        {"$defs": {"1st item": {"type": "string"}}, "$ref": "#/$defs/1st item"},
        {"$defs": {"D1st_item": {"type": "string"}}, "$ref": "#/$defs/D1st_item"},
        ["a", 1],
    ),
    "allof-single": (
        {"allOf": [{"$ref": "#/$defs/a"}], "description": "x", "$defs": {"a": {"type": "string"}}},
        {"$ref": "#/$defs/a", "description": "x", "$defs": {"a": {"type": "string"}}},
        ["a", 1],
    ),
    "allof-merge-objects": (
        {
            "allOf": [
                {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
                {"type": "object", "properties": {"b": {"type": "integer"}}},
            ]
        },
        {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "integer"}},
            "required": ["a"],
            "additionalProperties": True,
        },
        [{"a": "x"}, {"a": "x", "b": 1}, {"a": "x", "b": "y"}, {"b": 1}, {"a": "x", "c": 0}],
    ),
    "nullable-type-array": (
        {"anyOf": [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}], "default": None},
        {"type": ["string", "null"], "enum": ["a", "b", None], "default": None},
        ["a", "c", None, 1],
    ),
    "const-union-to-enum": (
        {"anyOf": [{"type": "string", "const": "a"}, {"type": "string", "const": "b"}]},
        {"type": "string", "enum": ["a", "b"]},
        ["a", "b", "c", 1],
    ),
    "single-enum-to-const": (
        {"type": "string", "enum": ["only"]},
        {"type": "string", "const": "only"},
        ["only", "other"],
    ),
    "flatten-union": (
        {"anyOf": [{"anyOf": [{"type": "string"}, {"type": "boolean"}]}, {"type": "null"}]},
        {"anyOf": [{"type": "string"}, {"type": "boolean"}, {"type": "null"}]},
        ["a", True, None, 1],
    ),
    "oneof-to-anyof": (
        {"oneOf": [{"type": "string"}, {"type": "integer"}]},
        {"anyOf": [{"type": "string"}, {"type": "integer"}]},
        ["a", 1, 1.5, None],
    ),
    "drop-discriminator": (
        {
            "oneOf": [{"type": "string"}, {"type": "boolean"}],
            "discriminator": {"propertyName": "kind"},
        },
        {"anyOf": [{"type": "string"}, {"type": "boolean"}]},
        ["a", True, 1],
    ),
    "drop-unrecognised-format": (
        {"type": "string", "format": "binary"},
        {"type": "string"},
        ["a", ""],
    ),
}


def _valid(schema: object, instance: object, *, draft7: bool = False) -> bool:
    validator: Any = (Draft7Validator if draft7 else Draft202012Validator)(cast("Any", schema))
    return bool(validator.is_valid(instance))


def test_every_rule_has_a_case() -> None:
    assert set(CASES) == set(RULES)


@pytest.mark.parametrize("rule", CASES)
def test_rule(rule: str) -> None:
    given, expected, instances = CASES[rule]
    result, fired = normalise(given)
    assert result == expected
    assert rule in fired
    for instance in instances:
        same = _valid(given, instance, draft7=rule == "draft7-tuple") == _valid(result, instance)
        if RULES[rule].exact:
            assert same, instance


def test_approximate_rule_differs_only_where_its_caveat_says() -> None:
    given = {"type": "object", "patternProperties": {"^.*$": {"type": "integer"}}}
    result, fired = normalise(given)
    assert fired == ["match-all-pattern-properties"]
    assert not RULES["match-all-pattern-properties"].exact
    assert _valid(given, {"a": "x"}) == _valid(result, {"a": "x"})
    # A key with a line terminator: the pattern does not apply to it in ECMA-262.
    assert _valid(result, {"a\nb": "x"}) is False


def test_closed_member_blocks_the_allof_merge() -> None:
    given = {
        "allOf": [
            {
                "type": "object",
                "properties": {"a": {"type": "string"}},
                "additionalProperties": False,
            },
            {"type": "object", "properties": {"b": {"type": "string"}}},
        ]
    }
    result, fired = normalise(given)
    assert "allof-merge-objects" not in fired
    assert "allOf" in result  # type: ignore[operator]


def test_normalisation_is_idempotent_on_the_corpus() -> None:
    for emitter in EMITTERS:
        for path in (HERE / "corpus" / emitter).glob("*.json"):
            if path.name == "inexpressible.json":
                continue
            once, _ = normalise(load_json(path))
            twice, fired = normalise(once)
            assert twice == once, path
            assert fired == [] or set(fired) <= {"explicit-open-object"}, (path, fired)


def test_every_remaining_corpus_violation_has_a_rejection_reason() -> None:
    for emitter in EMITTERS:
        for path in (HERE / "corpus" / emitter).glob("*.json"):
            if path.name == "inexpressible.json":
                continue
            result, _ = normalise(load_json(path))
            for violation in profile_lint.lint(result):
                if violation.rule in ("meta-schema", "object-closure", "pattern-tokens"):
                    continue
                assert violation.rule in REJECTIONS, (path, str(violation))


def test_normalised_root_keeps_dialect() -> None:
    result, _ = normalise({"$schema": S, "type": "array", "items": {"$ref": "#"}})
    assert isinstance(result, dict)
    assert result["$schema"] == S
    assert result["$ref"] == "#/$defs/Root"
