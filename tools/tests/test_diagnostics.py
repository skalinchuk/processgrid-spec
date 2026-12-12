"""The diagnostics table and the reduction of validation outcomes."""

import json
import re
from typing import Any

import pytest

from pgspec.config import DIAGNOSTICS_PATH
from pgspec.diagnostics import Diagnostic, DiagnosticTable, TableError, load_table, parse_table
from pgspec.documents import JsonValue, load_json
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT, Repo


@pytest.fixture
def table(repository_table: DiagnosticTable) -> DiagnosticTable:
    return repository_table


def diagnose(
    schema: dict[str, Any], instance: JsonValue, table: DiagnosticTable
) -> list[tuple[str, str]]:
    schemas = SchemaSet.of({"s.schema.json": schema})
    return [(d.code, d.pointer) for d in schemas.diagnose("s.schema.json", instance, table)]


def test_table_covers_the_keywords_of_a_typed_subset(table: DiagnosticTable) -> None:
    expected = {
        "type", "required", "enum", "const", "additionalProperties", "unevaluatedProperties",
        "propertyNames", "minProperties", "maxProperties", "dependentRequired", "items",
        "unevaluatedItems", "contains", "minContains", "maxContains", "minItems", "maxItems",
        "uniqueItems", "minLength", "maxLength", "pattern", "format", "minimum", "maximum",
        "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "oneOf", "anyOf", "not", "$ref",
    }  # fmt: skip
    assert expected <= set(table.keywords)
    assert table.keywords["required"] == "PGS001"
    assert table.fallback not in table.keywords.values()
    assert table.code_for("no-such-keyword") == table.fallback
    assert table.code_for(None) == table.fallback


def test_table_codes_are_schema_level_and_titled(table: DiagnosticTable) -> None:
    for code, title in table.titles.items():
        assert re.fullmatch(r"PGS[0-9]{3}", code)
        assert title.strip()
    assert set(table.keywords.values()) | {table.fallback} == set(table.titles)


def good_table() -> dict[str, JsonValue]:
    return {
        "fallback": "PGS099",
        "keywords": {"required": "PGS001"},
        "codes": {"PGS001": {"title": "Missing"}, "PGS099": {"title": "Other"}},
    }


def test_parse_table_accepts_a_well_formed_table() -> None:
    parsed = parse_table(good_table())
    assert parsed.code_for("required") == "PGS001"
    assert parsed.code_for("type") == "PGS099"


@pytest.mark.parametrize(
    ("change", "pointer"),
    [
        ({"fallback": "PGS555"}, "/fallback"),
        ({"fallback": None}, "/fallback"),
        ({"keywords": {}}, "/keywords"),
        ({"keywords": {"required": "PGS777"}}, "/keywords/required"),
        ({"keywords": {"required": 1}}, "/keywords/required"),
        ({"codes": []}, "/codes"),
        (
            {"codes": {"S1": {"title": "x"}, "PGS001": {"title": "x"}, "PGS099": {"title": "x"}}},
            "/codes/S1",
        ),
        ({"codes": {"PGS001": {"title": ""}, "PGS099": {"title": "x"}}}, "/codes/PGS001"),
        ({"codes": {"PGS001": "x", "PGS099": {"title": "x"}}}, "/codes/PGS001"),
    ],
)
def test_parse_table_reports_where_it_is_malformed(
    change: dict[str, JsonValue], pointer: str
) -> None:
    with pytest.raises(TableError) as caught:
        parse_table({**good_table(), **change})
    assert pointer in [finding.pointer for finding in caught.value.findings]
    assert {finding.code.value for finding in caught.value.findings} == {"PGT002"}
    assert {finding.path for finding in caught.value.findings} == {DIAGNOSTICS_PATH}


def test_parse_table_rejects_a_non_object() -> None:
    with pytest.raises(TableError):
        parse_table([])


def test_load_table_reports_a_missing_or_unparsable_file(repo: Repo) -> None:
    with pytest.raises(TableError) as missing:
        load_table(repo.root)
    assert missing.value.findings[0].code.value == "PGT002"
    repo.write(DIAGNOSTICS_PATH, "{")
    with pytest.raises(TableError) as broken:
        load_table(repo.root)
    assert broken.value.findings[0].code.value == "PGD002"


# `additionalProperties: false` reports the member it rejects, here `a`, not its object.
MEMBER = {"additionalProperties": "/a"}

SCHEMA_PER_KEYWORD: list[tuple[str, dict[str, JsonValue], JsonValue]] = [
    ("type", {"type": "string"}, 1),
    ("required", {"required": ["a"]}, {}),
    ("enum", {"enum": [1]}, 2),
    ("const", {"const": 1}, 2),
    ("additionalProperties", {"additionalProperties": False}, {"a": 1}),
    ("unevaluatedProperties", {"unevaluatedProperties": False}, {"a": 1}),
    ("propertyNames", {"propertyNames": {"pattern": "^a"}}, {"b": 1}),
    ("minProperties", {"minProperties": 1}, {}),
    ("maxProperties", {"maxProperties": 0}, {"a": 1}),
    ("dependentRequired", {"dependentRequired": {"a": ["b"]}}, {"a": 1}),
    ("unevaluatedItems", {"unevaluatedItems": False}, [1]),
    ("contains", {"contains": {"const": 1}}, [2]),
    ("minContains", {"contains": {"const": 1}, "minContains": 2}, [1]),
    ("maxContains", {"contains": {"const": 1}, "maxContains": 1}, [1, 1]),
    ("minItems", {"minItems": 1}, []),
    ("maxItems", {"maxItems": 0}, [1]),
    ("uniqueItems", {"uniqueItems": True}, [1, 1]),
    ("minLength", {"minLength": 2}, "a"),
    ("maxLength", {"maxLength": 0}, "a"),
    ("pattern", {"pattern": "^a$"}, "b"),
    ("format", {"format": "uuid"}, "not-a-uuid"),
    ("minimum", {"minimum": 1}, 0),
    ("maximum", {"maximum": 1}, 2),
    ("exclusiveMinimum", {"exclusiveMinimum": 1}, 1),
    ("exclusiveMaximum", {"exclusiveMaximum": 1}, 1),
    ("multipleOf", {"multipleOf": 2}, 3),
    ("not", {"not": {"type": "string"}}, "a"),
    ("items", {"prefixItems": [{}], "items": False}, [1, 2]),
]


@pytest.mark.parametrize(
    ("keyword", "schema", "instance"), SCHEMA_PER_KEYWORD, ids=lambda v: str(v)[:24]
)
def test_each_keyword_maps_to_its_code_at_the_instance(
    keyword: str, schema: dict[str, Any], instance: JsonValue, table: DiagnosticTable
) -> None:
    assert diagnose(schema, instance, table) == [(table.keywords[keyword], MEMBER.get(keyword, ""))]
    assert table.keywords[keyword] != table.fallback


def test_false_schema_uses_the_fallback_code_at_the_forbidden_value(table: DiagnosticTable) -> None:
    assert diagnose({"properties": {"a": False}}, {"a": 1}, table) == [(table.fallback, "/a")]
    nested = {"properties": {"a": {"prefixItems": [True, False]}}}
    assert diagnose(nested, {"a": [1, 2]}, table) == [(table.fallback, "/a/1")]
    assert diagnose(nested, {"a": [1]}, table) == []


def test_false_branch_is_one_more_branch_that_fails(table: DiagnosticTable) -> None:
    schema = {"oneOf": [False, {"type": "string", "minLength": 2}]}
    assert diagnose(schema, "a", table) == [("PGS018", "")]
    assert diagnose(schema, "ab", table) == []


def test_closing_keywords_set_to_false(table: DiagnosticTable) -> None:
    """`items: false` points at the array; `additionalProperties: false` at the member."""
    schema = {"properties": {"o": {"additionalProperties": False}, "l": {"items": False}}}
    assert diagnose(schema, {"o": {"x": 1}, "l": [1]}, table) == [
        ("PGS009", "/l"),
        ("PGS005", "/o/x"),
    ]


def test_each_undeclared_member_is_reported_where_it_is(table: DiagnosticTable) -> None:
    schema: dict[str, JsonValue] = {
        "properties": {"kind": {"const": "skill"}},
        "patternProperties": {"^x-": {}},
        "additionalProperties": False,
    }
    instance: JsonValue = {"kind": "skill", "x-note": 1, "cases": [], "a/b": 2}
    assert diagnose(schema, instance, table) == [
        ("PGS005", "/a~1b"),
        ("PGS005", "/cases"),
    ]


def test_unresolvable_reference_met_during_validation_is_a_diagnostic(
    table: DiagnosticTable,
) -> None:
    assert diagnose({"$ref": "https://example.com/absent.json"}, 1, table) == [("PGS021", "")]


def test_required_points_at_the_object_missing_the_property(table: DiagnosticTable) -> None:
    schema = {"properties": {"spec": {"required": ["a", "b"]}}}
    assert diagnose(schema, {"spec": {}}, table) == [("PGS001", "/spec")]


def test_pointer_is_the_instance_location_of_the_violation(table: DiagnosticTable) -> None:
    schema = {
        "properties": {
            "steps": {
                "items": {"properties": {"a/b": {"type": "integer"}}, "additionalProperties": False}
            }
        }
    }
    instance: JsonValue = {"steps": [{"a/b": 1}, {"a/b": "x", "extra": 1}]}
    assert diagnose(schema, instance, table) == [
        ("PGS002", "/steps/1/a~1b"),
        ("PGS005", "/steps/1/extra"),
    ]


def test_property_names_points_at_the_object(table: DiagnosticTable) -> None:
    schema = {"properties": {"m": {"propertyNames": {"maxLength": 1}}}}
    assert diagnose(schema, {"m": {"long": 1}}, table) == [("PGS006", "/m")]


def test_forbidden_property_names_use_the_code_of_property_names(table: DiagnosticTable) -> None:
    # `propertyNames: false` forbids every name: the same violation as a name that fails a
    # pattern, so the same code at the same place, not the fallback of a `false` schema.
    assert diagnose({"propertyNames": False}, {"foo": 1}, table) == [("PGS006", "")]
    assert diagnose({"propertyNames": False}, {}, table) == []
    assert diagnose({"propertyNames": {"pattern": "^a"}}, {"foo": 1}, table) == [("PGS006", "")]
    nested = {"properties": {"m": {"propertyNames": False}}}
    assert diagnose(nested, {"m": {"foo": 1}}, table) == [("PGS006", "/m")]
    inner = {"propertyNames": {"allOf": [False]}}
    assert diagnose(inner, {"foo": 1}, table) == [("PGS006", "")]


@pytest.mark.parametrize(
    ("schema", "instance", "keyword"),
    [
        ({"contains": False}, [1], "contains"),
        ({"items": False}, [1], "items"),
        ({"additionalProperties": False}, {"a": 1}, "additionalProperties"),
        ({"unevaluatedProperties": False}, {"a": 1}, "unevaluatedProperties"),
        ({"unevaluatedItems": False}, [1], "unevaluatedItems"),
    ],
    ids=lambda v: str(v)[:32],
)
def test_keyword_set_to_false_keeps_its_own_code_at_the_container(
    schema: dict[str, Any], instance: JsonValue, keyword: str, table: DiagnosticTable
) -> None:
    member = MEMBER.get(keyword, "")
    assert diagnose(schema, instance, table) == [(table.keywords[keyword], member)]
    assert diagnose({"properties": {"v": schema}}, {"v": instance}, table) == [
        (table.keywords[keyword], "/v" + member)
    ]


def test_false_dependent_schema_forbids_the_object_that_has_the_property(
    table: DiagnosticTable,
) -> None:
    schema = {"properties": {"o": {"dependentSchemas": {"a": False}}}}
    assert diagnose(schema, {"o": {"a": 1}}, table) == [(table.fallback, "/o")]
    assert diagnose(schema, {"o": {"b": 1}}, table) == []


def test_property_called_like_the_keyword_is_not_mistaken_for_it(table: DiagnosticTable) -> None:
    schema = {"properties": {"propertyNames": {"type": "string"}}}
    assert diagnose(schema, {"propertyNames": 1}, table) == [("PGS002", "/propertyNames")]


def test_diagnostics_are_sorted_and_distinct(table: DiagnosticTable) -> None:
    schema = {
        "required": ["a", "b"],
        "properties": {"z": {"type": "string"}, "c": {"type": "string", "minLength": 1}},
        "allOf": [{"properties": {"z": {"type": "string"}}}],
    }
    assert diagnose(schema, {"z": 1, "c": ""}, table) == [
        ("PGS001", ""),
        ("PGS013", "/c"),
        ("PGS002", "/z"),
    ]


VARIANTS: dict[str, Any] = {
    "oneOf": [
        {
            "type": "object",
            "required": ["kind", "radius"],
            "properties": {"kind": {"const": "circle"}, "radius": {"type": "number"}},
        },
        {
            "type": "object",
            "required": ["kind", "side"],
            "properties": {"kind": {"const": "square"}, "side": {"type": "number"}},
        },
    ]
}


def test_one_of_reports_the_branch_the_discriminator_selects(table: DiagnosticTable) -> None:
    assert diagnose(VARIANTS, {"kind": "square", "side": "x"}, table) == [("PGS002", "/side")]
    assert diagnose(VARIANTS, {"kind": "circle"}, table) == [("PGS001", "")]


def test_one_of_with_no_candidate_branch_reports_the_keyword(table: DiagnosticTable) -> None:
    assert diagnose(VARIANTS, {"kind": "triangle"}, table) == [("PGS018", "")]
    assert diagnose(VARIANTS, "text", table) == [("PGS018", "")]


def test_one_of_with_several_candidate_branches_reports_the_keyword(table: DiagnosticTable) -> None:
    # Without the discriminator both branches fail only on `required`: neither is ruled out.
    assert diagnose(VARIANTS, {}, table) == [("PGS018", "")]


def test_one_of_matching_more_than_one_branch_reports_the_keyword(table: DiagnosticTable) -> None:
    schema = {"properties": {"n": {"oneOf": [{"type": "integer"}, {"minimum": 0}]}}}
    assert diagnose(schema, {"n": 1}, table) == [("PGS018", "/n")]


def test_any_of_reduces_like_one_of(table: DiagnosticTable) -> None:
    schema = {"anyOf": [{"type": "string", "minLength": 2}, {"type": "null"}]}
    assert diagnose(schema, "a", table) == [("PGS013", "")]
    assert diagnose(schema, 5, table) == [("PGS019", "")]


def test_nested_branching_is_reduced_recursively(table: DiagnosticTable) -> None:
    schema = {
        "properties": {
            "shape": {
                "oneOf": [
                    {"type": "string"},
                    {
                        "type": "object",
                        "properties": {
                            "size": {"anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}]}
                        },
                    },
                ]
            }
        }
    }
    assert diagnose(schema, {"shape": {"size": 0}}, table) == [("PGS016", "/shape/size")]
    assert diagnose(schema, {"shape": {"size": "x"}}, table) == [("PGS019", "/shape/size")]


def test_branch_reached_through_a_reference_is_reduced_the_same_way(table: DiagnosticTable) -> None:
    schema = {
        "$defs": {
            "a": {
                "required": ["kind"],
                "properties": {"kind": {"enum": ["a"]}, "v": {"type": "integer"}},
            }
        },
        "oneOf": [
            {"$ref": "#/$defs/a"},
            {"required": ["kind"], "properties": {"kind": {"const": "b"}}},
        ],
    }
    assert diagnose(schema, {"kind": "a", "v": "x"}, table) == [("PGS002", "/v")]


MODES: dict[str, Any] = {
    "oneOf": [
        {
            "type": "object",
            "required": ["kind"],
            "properties": {"kind": {"const": "a"}, "mode": {"enum": ["fast", "slow"]}},
        },
        {
            "type": "object",
            "required": ["kind"],
            "properties": {"kind": {"const": "b"}, "mode": {"const": "off"}},
        },
    ]
}


def test_enum_failure_inside_the_selected_branch_is_reported_at_its_place(
    table: DiagnosticTable,
) -> None:
    # `mode` is an ordinary member: only the discriminator `kind` rules a branch out.
    assert diagnose(MODES, {"kind": "a", "mode": "warp"}, table) == [("PGS003", "/mode")]
    assert diagnose(MODES, {"kind": "b", "mode": "fast"}, table) == [("PGS004", "/mode")]
    nested = {"properties": {"job": MODES}}
    assert diagnose(nested, {"job": {"kind": "a", "mode": 1}}, table) == [("PGS003", "/job/mode")]


def test_discriminator_value_no_branch_allows_reports_the_union(table: DiagnosticTable) -> None:
    assert diagnose(MODES, {"kind": "c", "mode": "fast"}, table) == [("PGS018", "")]
    assert diagnose(MODES, {"mode": "off"}, table) == [("PGS018", "")]


def test_discriminator_is_compared_as_json_data(table: DiagnosticTable) -> None:
    schema = {
        "anyOf": [
            {"required": ["v"], "properties": {"v": {"const": 1}, "n": {"type": "string"}}},
            {"required": ["v"], "properties": {"v": {"const": True}, "n": {"type": "null"}}},
        ]
    }
    assert diagnose(schema, {"v": load_json("1.0"), "n": 5}, table) == [("PGS002", "/n")]
    assert diagnose(schema, {"v": True, "n": 5}, table) == [("PGS002", "/n")]


def test_discriminator_is_found_through_references_and_all_of(table: DiagnosticTable) -> None:
    schema = {
        "$defs": {
            "kindA": {"const": "a"},
            "base": {"required": ["kind"]},
            "a": {
                "allOf": [{"$ref": "#/$defs/base"}],
                "properties": {"kind": {"$ref": "#/$defs/kindA"}, "mode": {"enum": ["x"]}},
            },
            "b": {
                "$id": "https://example.invalid/embedded",
                "$defs": {"kind": {"enum": ["b", "c"]}},
                "required": ["kind"],
                "properties": {"kind": {"$ref": "#/$defs/kind"}, "mode": {"const": "y"}},
            },
        },
        "properties": {"job": {"oneOf": [{"$ref": "#/$defs/a"}, {"$ref": "#/$defs/b"}]}},
    }
    assert diagnose(schema, {"job": {"kind": "a", "mode": "y"}}, table) == [("PGS003", "/job/mode")]
    assert diagnose(schema, {"job": {"kind": "c", "mode": "x"}}, table) == [("PGS004", "/job/mode")]


@pytest.mark.parametrize(
    "branches",
    [
        # Not required by every branch.
        [
            {"required": ["kind"], "properties": {"kind": {"const": "a"}, "mode": {"const": "x"}}},
            {"properties": {"kind": {"const": "b"}}},
        ],
        # A value that two branches allow.
        [
            {
                "required": ["kind"],
                "properties": {"kind": {"enum": ["a", "c"]}, "mode": {"const": 1}},
            },
            {"required": ["kind"], "properties": {"kind": {"enum": ["b", "c"]}}},
        ],
        # Not fixed by every branch.
        [
            {"required": ["kind"], "properties": {"kind": {"const": "a"}, "mode": {"const": "x"}}},
            {"required": ["kind"], "properties": {"kind": {"type": "string", "minLength": 9}}},
        ],
    ],
    ids=["not-required", "overlapping", "not-fixed"],
)
def test_union_without_a_discriminator_falls_back_to_the_union_code(
    branches: list[dict[str, Any]], table: DiagnosticTable
) -> None:
    # Only a `type` failure of the value rules a branch out here, so both branches remain.
    assert diagnose({"oneOf": branches}, {"kind": "a", "mode": "y"}, table) == [("PGS018", "")]
    typed = {"oneOf": [{"type": "string"}, *branches[:1]]}
    assert diagnose(typed, {"kind": "a", "mode": "y"}, table) == [("PGS004", "/mode")]


def test_values_fixed_in_several_places_are_intersected(table: DiagnosticTable) -> None:
    schema = {
        "oneOf": [
            {
                "required": ["kind"],
                "properties": {"kind": {"enum": ["a", "b"], "allOf": [{"const": "a"}]}},
                "allOf": [{"properties": {"kind": {"enum": ["a", "c"]}, "n": {"const": 1}}}],
            },
            {"required": ["kind"], "properties": {"kind": {"enum": ["b", "c"]}, "n": {"const": 2}}},
        ]
    }
    # The first branch allows `a` only, so the branches share no value of `kind`.
    assert diagnose(schema, {"kind": "a", "n": 2}, table) == [("PGS004", "/n")]
    assert diagnose(schema, {"kind": "c", "n": 1}, table) == [("PGS004", "/n")]


def test_reference_that_does_not_resolve_fixes_nothing(table: DiagnosticTable) -> None:
    schema = {
        "oneOf": [
            {"required": ["kind"], "properties": {"kind": {"$ref": "#/$defs/absent"}}},
            {"required": ["kind"], "properties": {"kind": {"const": "b"}}},
        ]
    }
    # `kind` is absent from the instance, so the validator never meets the reference.
    assert diagnose(schema, {}, table) == [("PGS018", "")]
    endless = {
        "$defs": {"loop": {"$ref": "#/$defs/loop"}},
        "oneOf": [
            {"required": ["kind"], "properties": {"kind": {"$ref": "#/$defs/loop"}}},
            {"required": ["kind"], "properties": {"kind": True}},
        ],
    }
    assert diagnose(endless, {}, table) == [("PGS018", "")]


def test_union_met_through_a_cycle_of_references_is_still_found(table: DiagnosticTable) -> None:
    schema: dict[str, Any] = {
        "$defs": {
            "one": {"$ref": "#/$defs/two"},
            "two": {"anyOf": [{"$ref": "#/$defs/one"}, {"type": "null"}, {"minimum": 1}]},
        },
        "properties": {"v": {"$ref": "#/$defs/leaf"}, "w": {"$ref": "#/$defs/loop"}},
    }
    schema["$defs"]["leaf"] = MODES
    schema["$defs"]["loop"] = {"$ref": "#/$defs/loop", "title": "refers to itself"}
    assert diagnose(schema, {"v": {"kind": "b", "mode": 1}}, table) == [("PGS004", "/v/mode")]


def test_union_that_cannot_be_inspected_falls_back_to_the_type_rule(table: DiagnosticTable) -> None:
    schema = {
        "$dynamicAnchor": "node",
        "anyOf": [{"type": "string"}, {"type": "object", "properties": {"n": {"type": "null"}}}],
        "properties": {"child": {"$dynamicRef": "#node"}},
    }
    assert diagnose(schema, {"child": {"n": 1}}, table) == [("PGS002", "/child/n")]


def test_reduction_does_not_depend_on_the_order_of_branches(table: DiagnosticTable) -> None:
    swapped = {"oneOf": list(reversed(VARIANTS["oneOf"]))}
    instances: list[JsonValue] = [{"kind": "square", "side": "x"}, {"kind": "triangle"}, {}]
    for instance in instances:
        assert diagnose(swapped, instance, table) == diagnose(VARIANTS, instance, table)


def test_committed_table_is_canonical_json() -> None:
    text = (REPOSITORY_ROOT / DIAGNOSTICS_PATH).read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n"


SHAPES: dict[str, Any] = {
    "anyOf": [
        {"type": "null"},
        {
            "type": "object",
            "properties": {"kind": {"const": "square"}, "side": {"type": "number"}},
            "required": ["kind", "side"],
        },
        {
            "type": "object",
            "properties": {"kind": {"enum": ["circle", "disc"]}, "radius": {"type": "number"}},
            "required": ["kind", "radius"],
        },
        {
            "type": "object",
            "properties": {"kind": {"const": 3}, "sides": {"type": "integer"}},
            "required": ["kind"],
        },
    ]
}


def unmatched(
    instance: JsonValue, table: DiagnosticTable, schema: dict[str, Any] | None = None
) -> Diagnostic:
    schemas = SchemaSet.of({"s.schema.json": schema or SHAPES})
    found = schemas.diagnose("s.schema.json", instance, table)
    assert len(found) == 1
    return found[0]


def test_an_unmatched_discriminated_any_of_names_its_discriminator(table: DiagnosticTable) -> None:
    wrong = unmatched({"kind": "triangle", "side": 1}, table)
    assert (wrong.code, wrong.pointer) == ("PGS019", "")
    assert wrong.expected == "kind: one of 3, circle, disc, square"
    assert wrong.fix is None
    assert "'triangle'" in wrong.message
    missing = unmatched({"side": 1}, table)
    assert missing.expected == "kind: one of 3, circle, disc, square"
    assert "missing" in missing.message
    assert missing.fix is None


def test_a_member_that_holds_a_value_of_the_discriminator_is_said_not_to_be_it(
    table: DiagnosticTable,
) -> None:
    renamed = unmatched({"shape": "disc", "radius": 2}, table)
    assert renamed.expected == "kind: one of 3, circle, disc, square"
    assert "'shape' is not the discriminator" in renamed.message
    assert renamed.fix == {
        "description": "Write 'shape' as 'kind': the union is told apart by 'kind'.",
        "replacement": {"pointer": "", "value": {"kind": "disc", "radius": 2}},
    }
    both = unmatched({"kind": "cube", "type": 3}, table)
    assert both.fix is not None and "replacement" not in both.fix
    assert "'type' is not the discriminator" in both.message
    nested = unmatched({"shape": {"kind": "disc"}}, table)
    assert nested.fix is None


def test_the_expected_member_is_only_for_a_discriminated_any_of(table: DiagnosticTable) -> None:
    assert unmatched(5, table).expected is None
    undiscriminated = {"anyOf": [{"type": "object", "required": ["a"]}, {"required": ["b"]}]}
    assert unmatched({}, table, undiscriminated).expected is None
    exclusive = {"oneOf": SHAPES["anyOf"][1:]}
    assert unmatched({"kind": "x"}, table, exclusive).expected is None


SCHEMA_DIAGNOSTICS_SECTION = "## Diagnostics of a schema violation\n"
JSON_BLOCK = re.compile(r"^```json\n(?P<body>.*?)^```$", re.DOTALL | re.MULTILINE)


def worked_examples() -> list[dict[str, Any]]:
    """The worked examples of the chapter's section on schema violations, in their order."""
    text = (REPOSITORY_ROOT / "docs" / "diagnostics.md").read_text(encoding="utf-8")
    start = text.index(SCHEMA_DIAGNOSTICS_SECTION)
    section = text[start : text.index("\n## ", start + len(SCHEMA_DIAGNOSTICS_SECTION))]
    examples: list[dict[str, Any]] = []
    for block in JSON_BLOCK.finditer(section):
        example = load_json(block["body"])
        assert isinstance(example, dict) and set(example) == {"schema", "instance", "diagnostics"}
        examples.append(example)
    return examples


def as_pairs(diagnostics: list[dict[str, str]]) -> list[tuple[str, str]]:
    return sorted((d["code"], d["pointer"]) for d in diagnostics)


def test_the_worked_examples_of_the_specification_are_what_the_reduction_gives(
    table: DiagnosticTable,
) -> None:
    examples = worked_examples()
    # Closed objects twice, property names, two keywords, unions three times.
    assert len(examples) == 7
    for example in examples:
        assert sorted(diagnose(example["schema"], example["instance"], table)) == as_pairs(
            example["diagnostics"]
        ), example


def test_a_worked_example_with_a_wrong_expectation_is_told_apart(table: DiagnosticTable) -> None:
    example = worked_examples()[0]
    wrong = [{"code": d["code"], "pointer": ""} for d in example["diagnostics"]]
    assert sorted(diagnose(example["schema"], example["instance"], table)) != as_pairs(wrong)
