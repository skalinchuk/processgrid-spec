"""The mapping from JSON Schema to profile types, on the schemas the type profile produces."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from expressions.cel import api
from expressions.cel import celtypes as t
from expressions.common.diagnostics import Json

SCHEMAS = Path(__file__).parent / "schemas"
EMITTERS = ["pydantic", "zod", "typebox"]


def normalised_union(emitter: str) -> Json:
    """The discriminated union of the corpus, as the normaliser rewrote it for `emitter`."""
    loaded: Json = json.loads(
        (SCHEMAS / f"discriminated-union-{emitter}.json").read_text(encoding="utf-8")
    )
    return loaded


@pytest.mark.parametrize("emitter", EMITTERS)
def test_a_normalised_union_is_written_with_any_of(emitter: str) -> None:
    schema = normalised_union(emitter)
    assert isinstance(schema, dict)
    assert "anyOf" in schema
    assert "oneOf" not in schema


@pytest.mark.parametrize("emitter", EMITTERS)
def test_the_tag_of_a_normalised_union_is_read(emitter: str) -> None:
    schemas = {"input": normalised_union(emitter)}
    checked = api.check("input.kind", schemas)
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    assert t.detailed_name(checked.type) == "enum('cat', 'dog')"
    outcome = api.run(checked, schemas, {"input": {"kind": "dog", "good": True}})
    assert outcome.error is None, outcome.error.message
    assert outcome.value == "dog"


@pytest.mark.parametrize("emitter", EMITTERS)
def test_a_variant_field_of_a_normalised_union_is_read_after_the_tag_test(emitter: str) -> None:
    schemas = {"input": normalised_union(emitter)}
    checked = api.check("input.kind == 'cat' ? input.lives : 0", schemas)
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    assert t.name(checked.type) == "int"
    cases: list[tuple[Json, Json]] = [
        ({"kind": "cat", "lives": 9}, 9),
        ({"kind": "dog", "good": True}, 0),
    ]
    for value, expected in cases:
        outcome = api.run(checked, schemas, {"input": value})
        assert outcome.error is None, outcome.error.message
        assert outcome.value == expected


@pytest.mark.parametrize("emitter", EMITTERS)
def test_a_variant_field_of_a_normalised_union_needs_the_tag_test(emitter: str) -> None:
    checked = api.check("input.lives", {"input": normalised_union(emitter)})
    assert [d.code for d in checked.diagnostics] == ["PGX209"]


def tagged(keyword: str) -> Json:
    return {
        keyword: [
            {
                "type": "object",
                "properties": {"kind": {"type": "string", "const": tag}, "n": {"type": "integer"}},
                "required": ["kind", "n"],
                "additionalProperties": False,
            }
            for tag in ("a", "b")
        ]
    }


@pytest.mark.parametrize("keyword", ["anyOf", "oneOf"])
def test_both_union_keywords_are_tagged_unions(keyword: str) -> None:
    checked = api.check("input.kind", {"input": tagged(keyword)})
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    assert t.name(checked.type) == "string"


def test_a_union_with_both_keywords_has_no_type() -> None:
    schema = tagged("anyOf")
    assert isinstance(schema, dict)
    checked = api.check("input.kind", {"input": {**schema, "oneOf": schema["anyOf"]}})
    assert [d.code for d in checked.diagnostics] == ["PGX217"]


def test_an_untagged_any_of_has_no_type() -> None:
    schema: Json = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    checked = api.check("input", {"input": schema})
    assert [d.code for d in checked.diagnostics] == ["PGX217"]


def record(additional: bool) -> Json:
    return {
        "type": "object",
        "properties": {"n": {"type": "integer"}},
        "required": ["n"],
        "additionalProperties": additional,
    }


def test_a_declared_field_of_an_open_object_is_read_when_extra_members_are_present() -> None:
    schemas = {"input": record(True)}
    checked = api.check("input.n", schemas)
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    outcome = api.run(checked, schemas, {"input": {"n": 1, "extra": 2}})
    assert outcome.error is None, outcome.error.message
    assert outcome.value == 1


def test_an_open_object_is_passed_on_with_its_extra_members() -> None:
    schemas = {"input": record(True)}
    checked = api.check("input", schemas)
    assert checked.ok, [(d.code, d.message) for d in checked.diagnostics]
    value: Json = {"n": 1, "extra": {"deep": [1, "two"]}}
    outcome = api.run(checked, schemas, {"input": value})
    assert outcome.error is None, outcome.error.message
    assert outcome.value == value
    whole = api.check_manifest_string("${ input }", schemas)
    assert whole.schema == record(True)


def test_an_undeclared_member_of_an_open_object_cannot_be_read() -> None:
    checked = api.check("input.extra", {"input": record(True)})
    assert [d.code for d in checked.diagnostics] == ["PGX202"]


def test_a_closed_object_still_rejects_an_extra_member() -> None:
    schemas = {"input": record(False)}
    checked = api.check("input.n", schemas)
    assert checked.ok
    outcome = api.run(checked, schemas, {"input": {"n": 1, "extra": 2}})
    assert outcome.error is not None
    assert outcome.error.code == "PGX306"
    assert "extra" in outcome.error.message


def test_the_type_of_an_open_object_says_that_it_is_open() -> None:
    open_type = t.from_schema(record(True))
    closed_type = t.from_schema(record(False))
    assert open_type != closed_type
    assert t.name(open_type) == "object(n: int, ...)"
    assert t.to_schema(open_type) == record(True)
    assert t.to_schema(closed_type) == record(False)


@pytest.mark.parametrize("emitter", EMITTERS)
def test_a_normalised_union_accepts_the_extra_members_its_variants_allow(emitter: str) -> None:
    schemas = {"input": normalised_union(emitter)}
    checked = api.check("input.kind == 'cat' ? input.lives : 0", schemas)
    assert checked.ok
    outcome = api.run(checked, schemas, {"input": {"kind": "cat", "lives": 9, "name": "Tom"}})
    assert outcome.error is None, outcome.error.message
    assert outcome.value == 9


def test_the_empty_list_converts_to_the_schema_of_exactly_the_empty_list() -> None:
    empty = api.check("[]", {})
    assert empty.ok
    assert t.to_schema(t.ListT(t.NEVER)) == {"type": "array", "maxItems": 0}
    assert t.to_schema(empty.type) == {"type": "array", "maxItems": 0}
    nested = t.to_schema(t.ListT(t.ListT(t.NEVER)))
    assert nested == {"type": "array", "items": {"type": "array", "maxItems": 0}}
    assert t.to_schema(t.ListT(t.INT)) == {"type": "array", "items": {"type": "integer"}}
