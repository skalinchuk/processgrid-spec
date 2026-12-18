"""The edge rule, PGV021: values written at positions that have a type."""

from __future__ import annotations

from typing import Any

import pytest

from authoring_checker.assignability import decide
from authoring_checker.bounds import bounded_schema
from authoring_checker.edges import UncheckedError, Written, value_type
from authoring_checker.expressions.cel.parser import parse
from authoring_checker.inference import schema_of
from authoring_checker.languages import language
from authoring_checker.static import check_static

from .conftest import LANGUAGES, SPEC_ROOT, assert_diagnostics

STRING: Any = {"type": "string"}
NUMBER: Any = {"type": "number"}
OPTIONAL_NOTE: Any = {
    "type": "object",
    "properties": {"grams": NUMBER, "note": STRING},
    "required": ["grams"],
    "additionalProperties": False,
}


def record(**properties: Any) -> Any:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def manifest(kind: str, name: str, spec: Any) -> Any:
    metadata = {"name": name, "version": "1.0.0"}
    return {"apiVersion": "processgrid/v1alpha1", "kind": kind, "metadata": metadata, "spec": spec}


def skill(name: str, input_: Any, output: Any) -> Any:
    return manifest("Skill", name, {"input": input_, "output": output})


COMPARE = skill("compare", record(measuredGrams=NUMBER), record(ok={"type": "boolean"}))


def process(steps: dict[str, Any], **spec: Any) -> Any:
    base = {"input": OPTIONAL_NOTE, "output": {}, "start": "first", "steps": steps}
    return manifest("Process", "main", {**base, **spec})


def call(with_: Any = None) -> dict[str, Any]:
    step: dict[str, Any] = {"kind": "skill", "uses": "compare@^1", "next": "done"}
    if with_ is not None:
        step["with"] = with_
    return {"first": step, "done": {"kind": "end", "output": {}}}


def run(manifests: dict[str, Any], lang: str = "cel") -> list[tuple[str, str]]:
    result = check_static(manifests, language(lang), SPEC_ROOT)
    assert_diagnostics(result.diagnostics)
    return sorted((str(d["code"]), str(d["pointer"])) for d in result.diagnostics)


WITH = "/spec/steps/first/with"


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize(
    ("with_", "expected"),
    [
        ({"measuredGrams": "${ input.grams }"}, []),
        ({"measuredGrams": 12.5}, []),
        ({"measuredGrams": "heavy"}, [("PGV021", WITH)]),
        ({"measuredGrams": "${ input.note }"}, [("PGV021", WITH)]),
        ({"measuredGrams": "about ${ input.grams } g"}, [("PGV021", WITH)]),
        ({"measuredGrams": True}, [("PGV021", WITH)]),
        ({"measuredGrams": [1]}, [("PGV021", WITH)]),
        ({"measuredGrams": 1, "extra": 2}, [("PGV021", WITH)]),
        ({}, [("PGV021", WITH)]),
        (None, [("PGV021", "/spec/steps/first")]),
    ],
)
def test_the_with_of_a_step_is_received_by_the_input_type(
    lang: str, with_: Any, expected: list[tuple[str, str]]
) -> None:
    assert run({"p.yaml": process(call(with_)), "s.yaml": COMPARE}, lang) == expected


BOOLEANS = {
    "cel": "${ input.grams > 1.0 }",
    "jsonata": "${ input.grams > 1 }",
    "jmespath": "${ input.grams > `1` }",
}
UNKNOWN = {
    "cel": None,
    "jsonata": "${ $lookup(input, 'grams') }",
    "jmespath": "${ input | grams }",
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_an_inferred_type_takes_part_and_an_unknown_one_does_not(lang: str) -> None:
    found = run(
        {"p.yaml": process(call({"measuredGrams": BOOLEANS[lang]})), "s.yaml": COMPARE}, lang
    )
    assert found == [("PGV021", WITH)]
    unknown = UNKNOWN[lang]
    if unknown is not None:
        steps = call({"measuredGrams": unknown})
        assert run({"p.yaml": process(steps), "s.yaml": COMPARE}, lang) == []
        steps = call({"measuredGrams": unknown, "extra": unknown})
        assert run({"p.yaml": process(steps), "s.yaml": COMPARE}, lang) == [("PGV021", WITH)]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_member_that_may_be_absent_needs_an_optional_target(lang: str) -> None:
    labels = skill("label", record(text=STRING), record(ok={"type": "boolean"}))
    optional = skill(
        "label",
        {
            "type": "object",
            "properties": {"text": STRING},
            "additionalProperties": False,
        },
        record(ok={"type": "boolean"}),
    )
    steps: Any = {
        "first": {
            "kind": "skill",
            "uses": "label@^1",
            "with": {"text": "${ input.note }"},
            "next": "done",
        },
        "done": {"kind": "end", "output": {}},
    }
    assert run({"p.yaml": process(steps), "s.yaml": labels}, lang) == [("PGV021", WITH)]
    assert run({"p.yaml": process(steps), "s.yaml": optional}, lang) == []


def test_a_target_union_where_a_type_is_unknown_is_not_checked() -> None:
    union = skill(
        "compare",
        {"anyOf": [record(measuredGrams=NUMBER), {"type": "null"}]},
        record(ok={"type": "boolean"}),
    )
    steps = call({"measuredGrams": UNKNOWN["jsonata"]})
    assert run({"p.yaml": process(steps), "s.yaml": union}, "jsonata") == []
    steps = call({"measuredGrams": "heavy"})
    assert run({"p.yaml": process(steps), "s.yaml": union}, "jsonata") == [("PGV021", WITH)]


def test_end_output_initial_state_and_assign() -> None:
    steps: Any = {
        "first": {"kind": "set", "assign": {"count": "many", "label": "x"}, "next": "done"},
        "done": {"kind": "end", "output": {"ok": 1}},
    }
    manifest_ = process(
        steps,
        output=record(ok={"type": "boolean"}),
        state=record(count={"type": "integer"}),
        initialState={"count": "${ input.grams }"},
    )
    assert run({"p.yaml": manifest_}) == [
        ("PGV021", "/spec/initialState"),
        ("PGV021", "/spec/steps/done/output"),
        ("PGV021", "/spec/steps/first/assign/count"),
    ]
    steps["first"]["assign"] = {"count": 3}
    steps["done"]["output"] = {"ok": True}
    manifest_["spec"]["initialState"] = {"count": 0}
    assert run({"p.yaml": manifest_}) == []


def composite(with_: Any, result: Any) -> Any:
    element: dict[str, Any] = {"id": "compare", "uses": "compare@^1"}
    if with_ is not None:
        element["with"] = with_
    return manifest(
        "Skill",
        "outer",
        {
            "input": OPTIONAL_NOTE,
            "output": record(ok={"type": "boolean"}),
            "implementation": {"kind": "composite", "steps": [element], "result": result},
        },
    )


def test_the_edges_of_a_composite_skill() -> None:
    good = composite({"measuredGrams": "${ input.grams }"}, {"ok": "${ steps.compare.output.ok }"})
    assert run({"o.yaml": good, "s.yaml": COMPARE}) == []
    bad = composite({"measuredGrams": "heavy"}, {"ok": "${ input.grams }"})
    assert run({"o.yaml": bad, "s.yaml": COMPARE}) == [
        ("PGV021", "/spec/implementation/result"),
        ("PGV021", "/spec/implementation/steps/0/with"),
    ]
    assert run({"o.yaml": composite(None, {"ok": True}), "s.yaml": COMPARE}) == [
        ("PGV021", "/spec/implementation/steps/0"),
    ]


def test_the_message_names_the_receiver_and_the_reason() -> None:
    result = check_static(
        {"p.yaml": process(call({"measuredGrams": "heavy"})), "s.yaml": COMPARE},
        language("cel"),
        SPEC_ROOT,
    )
    message = str(result.diagnostics[0]["message"])
    assert "the input type of 'compare'" in message
    assert "/properties/measuredGrams" in message


def written(text: str, *, ok: bool = True, whole: bool = True, plain: bool = False) -> Written:
    return Written(ok=ok, whole=whole, plain_path=plain, schema=None, text=text, scope=None)


def vt(value: Any, pointer: str, target: Any, sites: Any) -> Any:
    return value_type(value, pointer, target, sites, "cel")


def test_value_types() -> None:
    assert vt([], "", {}, {}) == {"type": "array", "maxItems": 0}
    assert vt([1], "", {}, {}) == {
        "type": "array",
        "prefixItems": [{"const": 1}],
        "items": False,
        "minItems": 1,
    }
    assert vt(None, "", {}, {}) == {"const": None}
    sites = {"/0": written("${ x }", ok=False)}
    item: Any = {"type": "array", "items": NUMBER}
    assert vt(["${ x }"], "", item, sites)["prefixItems"] == [NUMBER]
    tuple_: Any = {"type": "array", "prefixItems": [STRING], "items": False}
    assert vt(["${ x }"], "", tuple_, sites)["prefixItems"] == [STRING]
    assert vt(["${ x }", "${ x }"], "", tuple_, {**sites, "/1": sites["/0"]})["prefixItems"] == [
        STRING,
        {},
    ]
    with pytest.raises(UncheckedError):
        vt(["${ x }"], "", {"anyOf": [item]}, sites)
    assert vt("${ x }", "/0", True, sites) == {}
    open_: Any = {"type": "object", "additionalProperties": NUMBER}
    assert vt({"a": "${ x }"}, "", open_, {"/a": sites["/0"]})["properties"] == {"a": NUMBER}


def test_decisions_are_cached() -> None:
    pairs: list[tuple[Any, Any]] = [({"const": 1}, NUMBER), ({"const": "a"}, NUMBER)]
    first = decide(SPEC_ROOT, pairs)
    assert [v.assignable for v in first] == [True, False]
    assert decide(SPEC_ROOT, pairs) == first


COUNTS = {
    "cel": "${ input.items.size() }",
    "jsonata": "${ $count(input.items) }",
    "jmespath": "${ length(input.items) }",
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_count_is_a_non_negative_integer_in_every_language(lang: str) -> None:
    counted = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": STRING}},
        "required": ["items"],
        "additionalProperties": False,
    }
    steps = {"first": {"kind": "end", "output": {"n": COUNTS[lang]}}}
    any_count = process(steps, input=counted, output=record(n={"type": "integer"}))
    assert run({"p.yaml": any_count}, lang) == []
    counts = process(steps, input=counted, output=record(n={"type": "integer", "minimum": 0}))
    assert run({"p.yaml": counts}, lang) == []
    positive = process(steps, input=counted, output=record(n={"type": "integer", "minimum": 1}))
    assert run({"p.yaml": positive}, lang) == [("PGV021", "/spec/steps/first/output")]
    capped = process(steps, input=counted, output=record(n={"type": "integer", "maximum": 9}))
    assert run({"p.yaml": capped}, lang) == [("PGV021", "/spec/steps/first/output")]


@pytest.mark.parametrize(
    ("lang", "text", "schema"),
    [
        ("jsonata", "7", {"type": "integer"}),
        ("jsonata", "7.5", {"type": "number"}),
        ("jsonata", "7.0", {"type": "integer"}),
        ("jsonata", "$count(x)", {"type": "integer", "minimum": 0}),
        ("jsonata", "$count(x)[0]", None),
        ("jsonata", "x = 1", {"type": "boolean"}),
        ("jsonata", '"a"', {"type": "string"}),
        ("jsonata", "x + 1", None),
        ("jsonata", "1 +", None),
        ("jmespath", "`7`", {"type": "integer"}),
        ("jmespath", "`7.5`", {"type": "number"}),
        ("jmespath", "`true`", {"type": "boolean"}),
        ("jmespath", "length(x)", {"type": "integer", "minimum": 0}),
        ("jmespath", "`null`", {"type": "null"}),
        ("jmespath", "x", None),
    ],
)
def test_the_schema_of_an_expression(lang: str, text: str, schema: Any) -> None:
    assert schema_of(lang, text) == schema


BOUNDED_INPUT: Any = {
    "type": "object",
    "properties": {
        "readings": {
            "type": "array",
            "items": {"$ref": "#/$defs/reading"},
            "minItems": 1,
            "maxItems": 5,
            "uniqueItems": True,
        },
        "maybe": {"type": ["array", "null"], "items": {"type": "integer", "minimum": 1}},
        "label": {"type": "string", "maxLength": 4},
        "rates": {"type": "object", "additionalProperties": {"type": "number", "minimum": 0}},
    },
    "required": ["readings", "maybe", "label", "rates"],
    "additionalProperties": False,
    "$defs": {"reading": {"type": "number", "minimum": 0, "maximum": 14}},
}
READING: Any = {"type": "number", "minimum": 0, "maximum": 14}
LENGTHS: Any = {"minItems": 1, "maxItems": 5}


@pytest.mark.parametrize(
    ("text", "schema"),
    [
        ("${ input.label }", {"type": "string", "maxLength": 4}),
        ("${ input.readings.filter(r, r > 1.0) }", {"type": "array", "items": READING}),
        (
            "${ input.readings.filter(r, r > 1.0).filter(r, r < 9.0) }",
            {"type": "array", "items": READING},
        ),
        (
            "${ input.maybe != null ? input.maybe.filter(m, m > 1) : [] }",
            {"type": "array", "items": {"type": "integer"}},
        ),
        ("${ input.rates.filter(k, k != '') }", {"type": "array", "items": {"type": "string"}}),
        ("${ [1, 2].filter(n, n > 1) }", {"type": "array", "items": {"type": "integer"}}),
        ("${ size(input.readings) }", {"type": "integer", "minimum": 0}),
        ("${ input.label.size() }", {"type": "integer", "minimum": 0}),
        ("${ input.readings.filter(r, r > 1.0).size() }", {"type": "integer", "minimum": 0}),
        ("${ size(input.readings) - 1 }", {"type": "integer"}),
        (
            "${ input.readings.map(r, r) }",
            {"type": "array", "items": {"type": "number"}, **LENGTHS},
        ),
        (
            "${ input.readings.map(r, r * 2.0).map(r, r > 1.0) }",
            {"type": "array", "items": {"type": "boolean"}, **LENGTHS},
        ),
        (
            "${ input.readings.filter(r, r > 1.0).map(r, r) }",
            {"type": "array", "items": {"type": "number"}},
        ),
        ("${ input.rates.map(k, k) }", {"type": "array", "items": {"type": "string"}}),
        ("${ [1, 2].map(n, n) }", {"type": "array", "items": {"type": "integer"}}),
        ("${ [].map(n, 1) }", {"type": "array", "maxItems": 0}),
        ("${ [] }", {"type": "array", "maxItems": 0}),
        ("${ [] + [] }", {"type": "array", "maxItems": 0}),
        ("${ [[]] }", {"type": "array", "items": {"type": "array", "maxItems": 0}}),
        ("${ [] + [1] }", {"type": "array", "items": {"type": "integer"}}),
    ],
)
def test_the_schema_of_a_cel_expression_keeps_declared_bounds(text: str, schema: Any) -> None:
    checked = language("cel").check(text, {"input": BOUNDED_INPUT})
    assert checked.diagnostics == []
    assert checked.schema == schema


def test_bounded_schema_falls_back_to_the_cel_type() -> None:
    scopes = {"input": BOUNDED_INPUT}
    assert bounded_schema(parse("size(1, 2)").node, scopes) is None
    assert bounded_schema(parse("input.label.filter(c, true)").node, scopes) is None
    assert bounded_schema(parse("input.unknown.filter(c, true)").node, scopes) is None
    assert bounded_schema(parse("input.rates.filter(k, true)").node, scopes) is None
    odd: Any = {"input": {"type": "array", "items": {"$ref": "#/$defs/missing"}}}
    assert bounded_schema(parse("input.filter(x, true)").node, odd) == {
        "type": "array",
        "items": {"$ref": "#/$defs/missing"},
    }
    nested: Any = {"input": {"type": "array", "items": {"$ref": "#/a/b"}, "a": 1}}
    assert bounded_schema(parse("input.filter(x, true)").node, nested) == {
        "type": "array",
        "items": {"$ref": "#/a/b"},
    }
    assert bounded_schema(parse("input.filter(x, true)").node, {"input": {"type": "array"}}) is None
    assert bounded_schema(parse("[1].filter(x, true)").node, scopes) is None
    assert bounded_schema(parse("input.label.map(c, c)").node, scopes) is None
    assert bounded_schema(parse("input.unknown.map(c, c)").node, scopes) is None


@pytest.mark.parametrize(
    ("target", "assignable"),
    [
        ({"type": "array", "items": STRING}, True),
        ({"type": "array", "items": STRING, "minItems": 0}, True),
        ({"type": "array", "items": STRING, "minItems": 1}, False),
    ],
)
def test_the_empty_list_is_assignable_where_the_empty_array_is(
    target: Any, assignable: bool
) -> None:
    source = language("cel").check("${ [] }", {}).schema
    assert source == {"type": "array", "maxItems": 0}
    assert decide(SPEC_ROOT, [(source, target)])[0].assignable is assignable
