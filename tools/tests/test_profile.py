"""The type profile: every schema the profile binds is a profile schema."""

import shutil
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest
import yaml

from pgspec import profile, schemas
from pgspec.check import Report
from pgspec.config import PROFILE_META_SCHEMA_PATH, SPEC_BASE_URI
from pgspec.documents import JsonValue, load_document
from pgspec.profile import REFERENCE_FORM, RULES, Documents, Violation, is_integer_value, lint

from .conftest import REPOSITORY_ROOT, Repo

CORPUS = cast(
    "list[dict[str, object]]",
    yaml.safe_load((Path(__file__).parent / "out-of-profile.yaml").read_text(encoding="utf-8")),
)
SCHEMA = "schemas/sample.schema.json"


@pytest.fixture
def profiled(repo: Repo) -> Repo:
    """Return a repository with the meta-schema of the profile, so that the profile binds."""
    target = repo.root / PROFILE_META_SCHEMA_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPOSITORY_ROOT / PROFILE_META_SCHEMA_PATH, target)
    return repo


def rules_of(body: dict[str, object]) -> list[str]:
    """Return the rules one schema file breaks, by the walk and the code rules."""
    uri = SPEC_BASE_URI + SCHEMA
    schema = cast("JsonValue", body)
    return [violation.rule for violation in lint(uri, schema, Documents({uri: schema}))]


def outside(repo: Repo) -> list[str]:
    """Return the profile findings, each as ``pointer [rule]``."""
    return [
        f"{f.path}#{f.pointer} {f.message.split(']')[0].split('[')[1]}"
        for f in repo.check().sorted_findings()
        if f.code.value == "PGM008"
    ]


def test_every_schema_of_this_repository_is_in_the_profile(repository_report: Report) -> None:
    report = repository_report
    assert [f.render() for f in report.sorted_findings() if f.code.value == "PGM008"] == []


def test_reference_form_is_the_form_the_meta_schema_states() -> None:
    meta = load_document(REPOSITORY_ROOT / PROFILE_META_SCHEMA_PATH)
    assert isinstance(meta, dict)
    defs = meta["$defs"]
    assert isinstance(defs, dict)
    reference = defs["reference"]
    assert isinstance(reference, dict)
    properties = reference["properties"]
    assert isinstance(properties, dict)
    ref = properties["$ref"]
    assert isinstance(ref, dict)
    assert ref["pattern"] == REFERENCE_FORM


def test_corpus_is_large_enough_and_names_known_rules() -> None:
    assert len(CORPUS) >= 30
    assert {str(case["rule"]) for case in CORPUS} <= set(RULES)


@pytest.mark.parametrize("case", CORPUS, ids=[str(case["name"]) for case in CORPUS])
def test_out_of_profile_schema_is_reported_for_its_reason(case: dict[str, object]) -> None:
    body = case["schema"]
    assert isinstance(body, dict)
    assert case["rule"] in rules_of(cast("dict[str, object]", body))


def test_profile_schema_has_no_profile_finding(profiled: Repo) -> None:
    profiled.schema(
        SCHEMA,
        {
            "type": "object",
            "properties": {
                "kind": {"const": "a"},
                "size": {"type": "integer", "minimum": 0, "maximum": 10},
                "tags": {"$ref": "#/$defs/tags"},
                "other": {"$ref": "other.schema.json#/$defs/code"},
            },
            "required": ["kind"],
            "additionalProperties": False,
            "$defs": {"tags": {"type": "array", "items": {"type": "string", "pattern": "^a$"}}},
        },
    )
    profiled.schema(
        "schemas/other.schema.json",
        {"$defs": {"code": {"type": ["string", "null"], "enum": ["a", None]}}},
    )
    assert profiled.codes() == []


def test_the_profile_binds_schemas_and_conformance_only(profiled: Repo) -> None:
    body: dict[str, object] = {"type": "object"}
    profiled.schema("schemas/common/a.schema.json", body)
    profiled.schema("conformance/b.schema.json", body)
    profiled.schema("profiles/c.schema.json", body)
    assert outside(profiled) == [
        "conformance/b.schema.json# object-closure",
        "schemas/common/a.schema.json# object-closure",
    ]


def test_without_the_meta_schema_nothing_is_bound(repo: Repo) -> None:
    repo.schema(SCHEMA, {"type": "object"})
    assert outside(repo) == []


def test_invalid_meta_schema_leaves_the_code_rules(profiled: Repo) -> None:
    profiled.schema(PROFILE_META_SCHEMA_PATH, {"type": 1})
    profiled.schema(SCHEMA, {"type": "object"})
    assert outside(profiled) == [f"{SCHEMA}# object-closure"]


def test_meta_schema_stays_binding_where_the_walk_finds_nothing(
    profiled: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    def nothing(*_arguments: object) -> list[Violation]:
        return []

    monkeypatch.setattr(schemas, "lint", nothing)
    # Loading is remembered by the bytes of the files; the walk replaced here changes it.
    schemas.forget_loaded_schemas()
    profiled.schema(SCHEMA, {"type": "object", "properties": {"a": {"type": "string"}}})
    findings = [f for f in profiled.check().sorted_findings() if f.code.value == "PGM008"]
    schemas.forget_loaded_schemas()
    assert [(f.pointer, "[meta-schema]" in f.message) for f in findings] == [("", True)]


def test_union_branches_are_followed_into_other_files(profiled: Repo) -> None:
    profiled.schema(
        "schemas/parts.schema.json",
        {
            "$defs": {
                "text": {"type": "string"},
                "file": {
                    "type": "object",
                    "properties": {"file": {"type": "string"}},
                    "required": ["file"],
                    "additionalProperties": False,
                },
                "word": {"type": "string", "maxLength": 3},
            }
        },
    )
    profiled.schema(
        SCHEMA,
        {
            "$defs": {
                "good": {
                    "anyOf": [
                        {"$ref": "parts.schema.json#/$defs/text"},
                        {"$ref": "parts.schema.json#/$defs/file"},
                    ]
                },
                "bad": {
                    "anyOf": [
                        {"$ref": "parts.schema.json#/$defs/text"},
                        {"$ref": "parts.schema.json#/$defs/word"},
                    ]
                },
            }
        },
    )
    assert outside(profiled) == [f"{SCHEMA}#/$defs/bad/anyOf union"]


def test_discriminated_object_union_is_allowed(profiled: Repo) -> None:
    def branch(tag: str) -> dict[str, object]:
        return {
            "type": "object",
            "properties": {"kind": {"$ref": f"#/$defs/{tag}"}, "x": {"type": "integer"}},
            "required": ["kind"],
            "additionalProperties": False,
        }

    profiled.schema(
        SCHEMA,
        {
            "anyOf": [branch("a"), branch("b"), {"type": "null"}],
            "$defs": {"a": {"const": "a"}, "b": {"const": "b"}},
        },
    )
    assert outside(profiled) == []
    profiled.schema(SCHEMA, {"anyOf": [branch("a"), branch("a")], "$defs": {"a": {"const": "a"}}})
    assert outside(profiled) == [f"{SCHEMA}#/anyOf union"]


CODE_RULE_CASES: list[tuple[dict[str, object], str]] = [
    ({"anyOf": [{"type": "object", "additionalProperties": True}, {}]}, "union"),
    (
        {
            "anyOf": [
                {"type": "object", "additionalProperties": True},
                {"type": "object", "additionalProperties": False},
            ]
        },
        "union",
    ),
    ({"anyOf": [{"$ref": "#/$defs/x"}, {"type": "string"}], "$defs": {"x": 1}}, "value"),
    ({"$ref": "#/$defs/missing"}, "ref-resolves"),
    ({"type": "string", "enum": ["a"], "const": "b"}, "literal-overlap"),
    ({"type": "string", "enum": []}, "literal"),
    ({"type": "string", "enum": [["a"]]}, "literal"),
    ({"type": "string", "enum": ["a", "a"]}, "literal"),
    ({"type": "integer", "const": 1.5}, "literal-type"),
    ({"type": "number", "minimum": 2, "exclusiveMaximum": 2}, "bounds"),
    ({"type": "number", "multipleOf": 0}, "value"),
    ({"type": "number", "minimum": "1"}, "value"),
    ({"type": "string", "minLength": -1}, "value"),
    ({"type": "string", "contentEncoding": 1}, "value"),
    ({"type": "string", "pattern": 1}, "value"),
    ({"type": "array", "items": True}, "items-form"),
    ({"type": "array", "prefixItems": []}, "items-form"),
    ({"type": "array", "minItems": "x"}, "value"),
    ({"type": "array", "uniqueItems": 1}, "value"),
    ({"type": "array", "minItems": 3, "maxItems": 1}, "bounds"),
    ({"type": "object", "additionalProperties": 1}, "value"),
    ({"type": "object", "additionalProperties": False, "properties": 1}, "value"),
    ({"type": "object", "additionalProperties": False, "required": [1]}, "value"),
    (
        {
            "type": "object",
            "additionalProperties": False,
            "required": ["a", "a"],
            "properties": {"a": {}},
        },
        "value",
    ),
    ({"type": "object", "additionalProperties": False, "propertyNames": {}}, "map-form"),
    ({"type": "object", "additionalProperties": {}, "propertyNames": 1}, "value"),
    ({"type": "object", "additionalProperties": {}, "propertyNames": {"type": 1}}, "type"),
    (
        {"type": "object", "additionalProperties": {}, "propertyNames": {"pattern": "(?=a)"}},
        "pattern",
    ),
    (
        {"type": "object", "additionalProperties": {}, "propertyNames": {"const": "a"}},
        "keyword",
    ),
    ({"type": ["string", "integer"]}, "type"),
    ({"type": 1}, "type"),
    ({"title": 1}, "value"),
    ({"$defs": 1}, "value"),
    ({"$defs": {"1x": {}}}, "def-name"),
    ({"$id": ""}, "value"),
    ({"$ref": "#"}, "ref-form"),
    ({"anyOf": [{}]}, "union-form"),
    ({"anyOf": [{"type": "string"}, {"type": "null"}], "oneOf": []}, "union-form"),
    ({"$defs": {"a": {"$ref": "#/$defs/b"}, "b": {"$ref": "#/$defs/a"}}}, "recursion"),
]


@pytest.mark.parametrize(("body", "expected"), CODE_RULE_CASES)
def test_code_rules(body: dict[str, object], expected: str) -> None:
    assert expected in rules_of(body)


def test_reference_to_a_missing_file_is_reported(profiled: Repo) -> None:
    profiled.schema(SCHEMA, {"$ref": "absent.schema.json"})
    assert outside(profiled) == [f"{SCHEMA}#/$ref ref-resolves"]


def test_recursion_through_a_constructor_is_allowed(profiled: Repo) -> None:
    profiled.schema(
        SCHEMA,
        {
            "$defs": {
                "tree": {
                    "type": "object",
                    "properties": {
                        "children": {"type": "array", "items": {"$ref": "#/$defs/tree"}}
                    },
                    "additionalProperties": False,
                }
            }
        },
    )
    assert outside(profiled) == []


OTHER = "schemas/other.schema.json"


def test_roots_that_refer_to_each_other_are_unguarded_recursion(profiled: Repo) -> None:
    profiled.schema(SCHEMA, {"$ref": "other.schema.json"})
    profiled.schema(OTHER, {"$ref": "sample.schema.json"})
    assert outside(profiled) == [f"{OTHER}# recursion", f"{SCHEMA}# recursion"]


def test_a_root_without_definitions_is_part_of_the_graph() -> None:
    first, second = SPEC_BASE_URI + SCHEMA, SPEC_BASE_URI + OTHER
    roots: dict[str, JsonValue] = {
        first: {"anyOf": [{"$ref": "other.schema.json"}, {"type": "null"}]},
        second: {"$ref": "sample.schema.json#"},
    }
    documents = Documents(roots)
    assert "recursion" in [v.rule for v in lint(first, roots[first], documents)]
    assert "recursion" in [v.rule for v in lint(second, roots[second], documents)]


def test_a_root_that_reaches_a_definition_of_another_file_and_back(profiled: Repo) -> None:
    profiled.schema(SCHEMA, {"$ref": "other.schema.json#/$defs/back"})
    profiled.schema(OTHER, {"$defs": {"back": {"$ref": "sample.schema.json"}}})
    assert outside(profiled) == [f"{OTHER}#/$defs/back recursion", f"{SCHEMA}# recursion"]


def test_roots_that_refer_to_each_other_through_a_property_are_allowed(profiled: Repo) -> None:
    profiled.schema(
        SCHEMA,
        {
            "type": "object",
            "properties": {"next": {"$ref": "other.schema.json"}},
            "additionalProperties": False,
        },
    )
    profiled.schema(OTHER, {"$ref": "sample.schema.json"})
    assert outside(profiled) == []


def test_numbers_are_compared_exactly() -> None:
    assert is_integer_value(Decimal("2.0"))
    assert not is_integer_value(Decimal("2.5"))
    assert not is_integer_value(True)
    assert profile.value_types([]) == frozenset({"array"})
    assert profile.value_types({}) == frozenset({"object"})


def test_documents_resolve_only_what_exists() -> None:
    uri = SPEC_BASE_URI + SCHEMA
    root: JsonValue = {
        "$defs": {"a": {"type": "string"}, "l": {"anyOf": [{"type": "string"}, {"type": "null"}]}}
    }
    documents = Documents({uri: root})
    assert documents.resolve(uri, "#/$defs/a") is not None
    assert documents.resolve(uri, "#/$defs/l/anyOf/1") is not None
    assert documents.resolve(uri, "#/$defs/l/anyOf/9") is None
    assert documents.resolve(uri, "http://[") is None
    assert documents.deref(uri, {"$ref": "#/$defs/zzz"})[1] == {"$ref": "#/$defs/zzz"}
    assert documents.discriminator(uri, [{"type": "string"}, 1]) is None
    assert lint(uri, root, documents) == []
