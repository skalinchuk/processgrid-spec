"""Schema files: (a) schemas."""

import pytest

from pgspec.config import JSON_SCHEMA_DIALECT, SPEC_BASE_URI
from pgspec.schemas import is_schema_path, schema_id

from .conftest import Repo


def test_schema_satisfying_every_rule_passes(repo: Repo) -> None:
    repo.schema("schemas/process.schema.json", {"type": "object"})
    repo.schema("profiles/core.schema.json", {"type": "string", "format": "uuid"})
    repo.schema("conformance/case.schema.json", {"type": "object"})
    report = repo.check()
    assert report.sorted_findings() == []
    assert report.schemas == 3


def test_schema_id_is_the_base_plus_the_repository_path() -> None:
    assert (
        schema_id("schemas/common/a.schema.json") == SPEC_BASE_URI + "schemas/common/a.schema.json"
    )
    assert SPEC_BASE_URI == "https://processgrid.dev/spec/"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("schemas/a.schema.json", True),
        ("schemas/common/a.schema.json", True),
        ("profiles/a.schema.json", True),
        ("conformance/case.schema.json", True),
        ("schemas/index.json", False),
        ("schemas/a.schema.yaml", False),
        ("examples/a.schema.json", False),
        ("tools/schemas/a.schema.json", False),
    ],
)
def test_which_files_are_schemas(path: str, expected: bool) -> None:
    assert is_schema_path(path) is expected


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"$schema": None}, f"#/$schema: PGM002 `$schema` must be {JSON_SCHEMA_DIALECT}"),
        (
            {"$schema": "http://json-schema.org/draft-07/schema#"},
            f"#/$schema: PGM002 `$schema` must be {JSON_SCHEMA_DIALECT}",
        ),
        ({"$id": None}, f"#/$id: PGM003 `$id` must be {SPEC_BASE_URI}schemas/a.schema.json"),
        (
            {"$id": SPEC_BASE_URI + "schemas/other.schema.json"},
            f"#/$id: PGM003 `$id` must be {SPEC_BASE_URI}schemas/a.schema.json",
        ),
        ({"title": None}, "#/title: PGM004 `title` must be a non-empty string"),
        ({"title": "  "}, "#/title: PGM004 `title` must be a non-empty string"),
        ({"description": None}, "#/description: PGM005 `description` must be a non-empty string"),
        ({"description": ""}, "#/description: PGM005 `description` must be a non-empty string"),
        (
            {"properties": {"a": {"$ref": "missing.schema.json"}}},
            "#/properties/a/$ref: PGM006 `$ref` 'missing.schema.json' does not resolve to a "
            "schema in this repository",
        ),
        (
            {"$ref": "#/$defs/absent"},
            "#/$ref: PGM006 `$ref` '#/$defs/absent' does not resolve to a schema in this "
            "repository",
        ),
        (
            {"items": {"$ref": "https://example.com/elsewhere.json"}},
            "#/items/$ref: PGM006 `$ref` 'https://example.com/elsewhere.json' does not resolve "
            "to a schema in this repository",
        ),
        (
            {"properties": {"when": {"format": "date-time"}}},
            "#/properties/when/format: PGM007 format 'date-time' is not asserted by this checker",
        ),
    ],
)
def test_schema_breaking_one_rule_is_a_finding(
    repo: Repo, overrides: dict[str, object], expected: str
) -> None:
    repo.schema("schemas/a.schema.json", overrides)
    assert repo.codes() == ["schemas/a.schema.json" + expected]


def test_schema_invalid_under_the_meta_schema_is_a_finding(repo: Repo) -> None:
    repo.schema("schemas/a.schema.json", {"type": "objekt", "properties": {"n": {"minimum": "1"}}})
    findings = repo.codes()
    assert [line.split(" ")[0:2] for line in findings] == [
        ["schemas/a.schema.json#/properties/n/minimum:", "PGM001"],
        ["schemas/a.schema.json#/type:", "PGM001"],
    ]


def test_schema_file_that_is_not_an_object_or_not_json_is_a_finding(repo: Repo) -> None:
    repo.write("schemas/a.schema.json", "[]\n")
    repo.write("schemas/b.schema.json", "{\n")
    findings = repo.codes()
    assert findings[0] == "schemas/a.schema.json#: PGM001 a schema file must hold an object"
    assert findings[1].startswith("schemas/b.schema.json:2: PGD002 invalid JSON")
    assert len(findings) == 2


def test_references_between_schemas_resolve_locally_by_id(repo: Repo) -> None:
    repo.schema(
        "schemas/common/name.schema.json",
        {"$defs": {"name": {"type": "string", "minLength": 1}}},
    )
    repo.schema(
        "schemas/thing.schema.json",
        {
            "type": "object",
            "properties": {
                "relative": {"$ref": "common/name.schema.json#/$defs/name"},
                "absolute": {"$ref": SPEC_BASE_URI + "schemas/common/name.schema.json#/$defs/name"},
                "local": {"$ref": "#/$defs/own"},
            },
            "$defs": {"own": {"type": "integer"}},
        },
    )
    repo.write_json("schemas/index.json", {"thing": "schemas/thing.schema.json"})
    repo.diagnostics_table()
    repo.write("examples/valid/thing/ok.yaml", "relative: a\nabsolute: b\nlocal: 1\n")
    repo.write("examples/invalid/thing/bad.yaml", "relative: ''\nabsolute: 3\nlocal: x\n")
    repo.write_json(
        "examples/invalid/thing/bad.yaml.expected.json",
        [
            {"code": "PGS013", "pointer": "/relative"},
            {"code": "PGS002", "pointer": "/absolute"},
            {"code": "PGS002", "pointer": "/local"},
        ],
    )
    assert repo.codes() == []


def test_ref_and_format_inside_data_keywords_are_not_keywords(repo: Repo) -> None:
    repo.schema(
        "schemas/a.schema.json",
        {
            "const": {"$ref": "nowhere", "format": "made-up"},
            "examples": [{"$ref": "nowhere"}],
            "default": {"format": "made-up"},
            "enum": [{"$ref": "nowhere"}],
            "properties": {"format": {"type": "string"}, "$ref": {"type": "string"}},
        },
    )
    assert repo.codes() == []
