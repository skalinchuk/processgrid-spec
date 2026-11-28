"""Each normalisation rule: what it rewrites, into what, and that the meaning is kept."""

from __future__ import annotations

from typing import Any, cast

import pytest
from jsonschema import Draft7Validator, Draft202012Validator

import profile_lint
from canonical import dumps, load_json
from normalise import APPROXIMATE_RULES, DECLINED, REJECTIONS, RULES, normalise, normalise_in_full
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
    "anchored-match-all-pattern-properties": (
        {"type": "object", "patternProperties": {"^.*$": {"type": "integer"}}},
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
    "const-within-enum": (
        {"type": "string", "const": "a", "enum": ["a", "b"]},
        {"type": "string", "const": "a"},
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
    result, fired = normalise(given, approximate=not RULES[rule].exact)
    assert result == expected
    assert rule in fired
    differs = [
        instance
        for instance in instances
        if _valid(given, instance, draft7=rule == "draft7-tuple") != _valid(result, instance)
    ]
    if RULES[rule].exact:
        assert differs == []
    else:
        # An approximate rule is marked so because it changes membership: show where.
        assert differs, "an approximate rule whose case shows no difference"


# Schemas whose normalisation once changed which instances they accept, each with the
# instances that showed it. Membership is decided by Draft 2020-12, before and after.
WITNESSES: list[tuple[str, dict[str, Any], list[object]]] = [
    (
        "oneOf of overlapping literals",
        {"oneOf": [{"const": "x"}, {"enum": ["x", "y"]}]},
        ["x", "y", "z", 1],
    ),
    (
        "oneOf of literals of several types",
        {"oneOf": [{"enum": [1, "a"]}, {"type": "integer", "enum": [1.0, 2]}, {"const": True}]},
        [1, 1.0, 2, "a", True, False, None],
    ),
    (
        "anyOf of literals with a type that excludes some",
        {"anyOf": [{"type": "string", "enum": ["a", 1]}, {"type": "integer", "const": 2}]},
        ["a", 1, 2, 2.0, "b"],
    ),
    ("const outside its enum", {"type": "string", "const": "a", "enum": ["b"]}, ["a", "b"]),
    ("const inside its enum", {"type": "number", "const": 1, "enum": [1.0, 2]}, [1, 1.0, 2]),
    (
        "allOf with a member fixed to true and to 1",
        {
            "allOf": [
                {"type": "object", "properties": {"x": {"const": True}}},
                {"type": "object", "properties": {"x": {"const": 1}}},
            ]
        },
        [{"x": 1}, {"x": True}, {}, {"x": 1.0}],
    ),
    (
        "allOf with a member fixed to 1 and to 1.0",
        {
            "allOf": [
                {"type": "object", "properties": {"x": {"const": 1}}},
                {"type": "object", "properties": {"x": {"const": 1.0}}},
            ]
        },
        [{"x": 1}, {"x": True}, {}, {"x": 2}],
    ),
    (
        "anyOf of literals true and 1",
        {"anyOf": [{"const": True}, {"const": 1}]},
        [True, 1, 1.0, False, 0],
    ),
    (
        "nullable with a literal",
        {"anyOf": [{"type": "integer", "const": 1}, {"type": "null"}]},
        [1, 1.0, True, None, 2],
    ),
]


@pytest.mark.parametrize(("name", "given", "instances"), WITNESSES, ids=[w[0] for w in WITNESSES])
def test_normalisation_keeps_membership(
    name: str, given: dict[str, Any], instances: list[object]
) -> None:
    result, _fired = normalise(given)
    for instance in instances:
        assert _valid(given, instance) == _valid(result, instance), (name, instance, result)


def test_const_outside_its_enum_is_rejected_not_rewritten() -> None:
    given = {"type": "string", "const": "a", "enum": ["b"]}
    result, fired = normalise(given)
    assert result == given
    assert fired == []
    assert "literal-overlap" in {v.rule for v in profile_lint.lint(result)}


def test_overlapping_one_of_keeps_only_the_values_one_branch_admits() -> None:
    result, _fired = normalise({"oneOf": [{"const": "x"}, {"enum": ["x", "y"]}]})
    assert result == {"const": "y"}


def test_members_equal_in_python_but_not_in_json_are_not_merged() -> None:
    given = {
        "allOf": [
            {"type": "object", "properties": {"x": {"const": True}}},
            {"type": "object", "properties": {"x": {"const": 1}}},
        ]
    }
    result, fired = normalise(given)
    assert "allof-merge-objects" not in fired
    assert "allOf" in result  # type: ignore[operator]


def test_anchored_match_all_pattern_is_rejected_by_default() -> None:
    # TypeBox's Type.Record(Type.String(), Type.Integer()), as committed in the corpus.
    given = cast("dict[str, Any]", load_json(HERE / "corpus" / "typebox" / "string-map.json"))
    assert list(given["patternProperties"]) == ["^.*$"]
    outcome = normalise_in_full(given)
    assert outcome.schema == given
    assert outcome.fired == []
    assert outcome.declined == [DECLINED["anchored-match-all-pattern-properties"]]
    assert "line terminator" in outcome.declined[0]
    assert {v.rule for v in profile_lint.lint(outcome.schema)} >= {"keyword"}
    # The key with an embedded newline is not matched by ^.*$, so the emitted schema
    # leaves its value unconstrained; the map the approximate rule writes does not.
    instance = {"a\nb": "x"}
    assert _valid(given, instance)
    assert _valid(outcome.schema, instance)
    approximate, fired = normalise(given, approximate=True)
    assert fired == ["anchored-match-all-pattern-properties"]
    assert not _valid(approximate, instance)


def test_no_approximate_rule_fires_by_default() -> None:
    assert "anchored-match-all-pattern-properties" in APPROXIMATE_RULES
    schemas: list[object] = [case[0] for case in CASES.values()]
    for emitter in EMITTERS:
        schemas += [
            load_json(p)
            for p in (HERE / "corpus" / emitter).glob("*.json")
            if p.name != "inexpressible.json"
        ]
    for schema in schemas:
        _result, fired = normalise(schema)
        assert APPROXIMATE_RULES.isdisjoint(fired), schema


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


UNION_FIXTURES = HERE.parent / "expressions" / "tests" / "schemas"


@pytest.mark.parametrize("emitter", EMITTERS)
def test_union_fixtures_of_the_expression_spike_are_current(emitter: str) -> None:
    """The expression spike keeps copies of the tagged unions this normaliser writes."""
    source = HERE / "corpus" / emitter / "discriminated-union.json"
    fixture = UNION_FIXTURES / f"discriminated-union-{emitter}.json"
    normalised = normalise_in_full(load_json(source))
    assert dumps(normalised.schema) == fixture.read_text(encoding="utf-8")
