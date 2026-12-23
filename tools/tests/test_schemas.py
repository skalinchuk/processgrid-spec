"""Schema files: (a) schemas."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from pgspec.cli import main
from pgspec.config import JSON_SCHEMA_DIALECT, SPEC_BASE_URI
from pgspec.findings import Code, Finding
from pgspec.schemas import SUPPORTED_FORMATS, is_schema_path, load_schemas, schema_id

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
    assert SPEC_BASE_URI == "https://processgrid.ai/spec/"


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


A = "schemas/a.schema.json"
NOT_A_SCHEMA = "resolves to a location that is not a schema"


NOT_SCHEMAS: list[tuple[dict[str, object], str, str]] = [
    ({"$ref": "#/title"}, "/$ref", "#/title"),
    ({"properties": {"a": {"$ref": "#/properties"}}}, "/properties/a/$ref", "#/properties"),
    ({"const": {"x": {}}, "items": {"$ref": "#/const/x"}}, "/items/$ref", "#/const/x"),
    ({"examples": [{}], "items": {"$ref": "#/examples/0"}}, "/items/$ref", "#/examples/0"),
    ({"required": ["a"], "$ref": "#/required"}, "/$ref", "#/required"),
    ({"allOf": [{}], "$ref": "#/allOf"}, "/$ref", "#/allOf"),
    ({"$defs": {"t": {"default": {}}}, "$ref": "#/$defs/t/default"}, "/$ref", "#/$defs/t/default"),
    ({"definitions": {"t": {}}, "$ref": "#/definitions/t"}, "/$ref", "#/definitions/t"),
    ({"type": "string", "$ref": "#/type/0"}, "/$ref", "#/type/0"),
    ({"$ref": "other.schema.json#/title"}, "/$ref", "other.schema.json#/title"),
    (
        {"$ref": "other.schema.json#/$defs/data/const"},
        "/$ref",
        "other.schema.json#/$defs/data/const",
    ),
]


@pytest.mark.parametrize(
    ("body", "pointer", "reference"), NOT_SCHEMAS, ids=[n[2] for n in NOT_SCHEMAS]
)
def test_reference_to_something_that_is_not_a_schema_is_a_finding(
    repo: Repo, body: dict[str, object], pointer: str, reference: str
) -> None:
    repo.schema("schemas/other.schema.json", {"$defs": {"data": {"const": {"type": "string"}}}})
    repo.schema(A, body)
    assert repo.codes() == [f"{A}#{pointer}: PGM006 `$ref` {reference!r} {NOT_A_SCHEMA}"]


def test_reference_to_a_schema_location_passes(repo: Repo) -> None:
    repo.schema("schemas/other.schema.json", {"$defs": {"data": {"const": 1}}, "items": True})
    repo.schema(
        A,
        {
            "$defs": {
                "t": {"properties": {"x": {"type": "string"}}},
                "yes": True,
                "a/b": {},
                "a b": {},
                "~": {},
            },
            "properties": {"a": {"type": "string"}},
            "items": {"type": "string"},
            "allOf": [
                {"$ref": "#"},
                {"$ref": "#/$defs/t"},
                {"$ref": "#/$defs/t/properties/x"},
                {"$ref": "#/$defs/yes"},
                {"$ref": "#/$defs/a~1b"},
                {"$ref": "#/$defs/a%20b"},
                {"$ref": "#/$defs/~0"},
                {"$ref": "#/properties/a"},
                {"$ref": "#/items"},
                {"$ref": "#/allOf/0"},
                {"$ref": "other.schema.json"},
                {"$ref": "other.schema.json#"},
                {"$ref": "other.schema.json#/$defs/data"},
                {"$ref": "other.schema.json#/items"},
                {"$ref": "a.schema.json#/$defs/t"},
            ],
        },
    )
    assert repo.codes() == []


EMBEDDED: dict[str, object] = {
    "type": "object",
    "properties": {"v": {"$ref": "#/$defs/inner"}, "w": {"$ref": "inner#/$defs/t"}},
    "$defs": {
        "inner": {
            "$id": "inner",
            "$defs": {"t": {"type": "integer"}},
            "$ref": "#/$defs/t",
        },
    },
}


def test_reference_inside_an_embedded_resource_resolves_from_its_own_base(repo: Repo) -> None:
    repo.schema(A, EMBEDDED)
    repo.schema("schemas/b.schema.json", {"$ref": SPEC_BASE_URI + "schemas/inner#/$defs/t"})
    repo.write_json("schemas/index.json", {"a": A, "b": "schemas/b.schema.json"})
    repo.diagnostics_table()
    repo.write("examples/valid/a/ok.yaml", "v: 1\nw: 2\n")
    repo.write("examples/valid/b/ok.yaml", "3\n")
    repo.write("examples/invalid/a/bad.yaml", "v: text\n")
    repo.write_json(
        "examples/invalid/a/bad.yaml.expected.json", [{"code": "PGS002", "pointer": "/v"}]
    )
    assert repo.codes() == []


def test_reference_from_an_embedded_resource_does_not_fall_back_to_the_file(repo: Repo) -> None:
    body: dict[str, object] = {
        "$defs": {
            "onlyInFile": {"type": "string"},
            "inner": {"$id": "inner", "$ref": "#/$defs/onlyInFile"},
        }
    }
    repo.schema(A, body)
    assert repo.codes() == [
        f"{A}#/$defs/inner/$ref: PGM006 `$ref` '#/$defs/onlyInFile' does not resolve to a schema "
        "in this repository"
    ]


def test_reference_to_an_anchor_resolves(repo: Repo) -> None:
    repo.schema(
        "schemas/common/name.schema.json",
        {"$defs": {"name": {"$anchor": "name", "type": "string", "minLength": 1}}},
    )
    repo.schema(
        A,
        {
            "$defs": {"count": {"$anchor": "count", "type": "integer"}},
            "properties": {
                "n": {"$ref": "#count"},
                "name": {"$ref": "common/name.schema.json#name"},
                "missing": {"$ref": "#absent"},
            },
        },
    )
    repo.write_json("schemas/index.json", {"a": A})
    repo.diagnostics_table()
    repo.write("examples/invalid/a/bad.yaml", "n: text\nname: ''\n")
    repo.write_json(
        "examples/invalid/a/bad.yaml.expected.json",
        [{"code": "PGS002", "pointer": "/n"}, {"code": "PGS013", "pointer": "/name"}],
    )
    assert repo.codes() == [
        f"{A}#/properties/missing/$ref: PGM006 `$ref` '#absent' does not resolve to a schema in "
        "this repository"
    ]


def test_dynamic_references_are_rejected_explicitly(repo: Repo) -> None:
    repo.schema(
        A,
        {
            "$dynamicAnchor": "node",
            "properties": {"child": {"$dynamicRef": "#node"}},
        },
    )
    assert repo.codes() == [
        f"{A}#/$dynamicAnchor: PGM006 `$dynamicAnchor` is not supported by this checker; use "
        "`$anchor` and `$ref`",
        f"{A}#/properties/child/$dynamicRef: PGM006 `$dynamicRef` is not supported by this "
        "checker; use `$anchor` and `$ref`",
    ]


def test_embedded_identifier_that_repeats_another_is_a_finding(repo: Repo) -> None:
    repo.schema("schemas/b.schema.json", {"type": "string"})
    repo.schema(
        A,
        {
            "$defs": {
                "one": {"$id": "inner"},
                "two": {"$id": "inner"},
                "three": {"$id": "b.schema.json"},
            }
        },
    )
    assert repo.codes() == [
        f"{A}#/$defs/three/$id: PGM003 embedded `$id` {SPEC_BASE_URI}schemas/b.schema.json is "
        "already the identifier of schemas/b.schema.json",
        f"{A}#/$defs/two/$id: PGM003 embedded `$id` {SPEC_BASE_URI}schemas/inner is already the "
        f"identifier of {A}#/$defs/one",
    ]


def test_reference_that_is_not_a_uri_is_a_finding_not_a_crash(repo: Repo) -> None:
    repo.schema(A, {"$ref": "http://[not-an-address"})
    assert repo.codes() == [
        f"{A}#/$ref: PGM006 `$ref` 'http://[not-an-address' does not resolve to a schema in this "
        "repository"
    ]


def test_reference_by_an_identifier_the_file_must_not_have_is_a_finding(repo: Repo) -> None:
    elsewhere = SPEC_BASE_URI + "schemas/elsewhere.schema.json"
    repo.schema("schemas/b.schema.json", {"$id": elsewhere})
    repo.schema(A, {"$ref": elsewhere})
    assert repo.codes() == [
        f"{A}#/$ref: PGM006 `$ref` {elsewhere!r} does not resolve to a schema in this repository",
        f"schemas/b.schema.json#/$id: PGM003 `$id` must be {SPEC_BASE_URI}schemas/b.schema.json",
    ]


@pytest.mark.parametrize(
    ("body", "pointer"),
    [
        ({"pattern": "["}, "/pattern"),
        ({"properties": {"x": {"pattern": "(unclosed"}}}, "/properties/x/pattern"),
        ({"patternProperties": {"^[a-": {}}}, "/patternProperties/^[a-"),
        ({"propertyNames": {"pattern": "a{2,1}"}}, "/propertyNames/pattern"),
        ({"items": {"anyOf": [{"pattern": "*"}]}}, "/items/anyOf/0/pattern"),
        ({"pattern": "a{99999999999}"}, "/pattern"),
        ({"pattern": "\\p{L}"}, "/pattern"),
    ],
)
def test_malformed_regular_expression_is_a_finding_at_its_place(
    repo: Repo, body: dict[str, object], pointer: str
) -> None:
    repo.schema(A, body)
    (finding,) = repo.codes()
    assert finding.startswith(f"{A}#{pointer}: PGM001 not a regular expression the checker can use")


def test_regular_expression_in_data_is_not_checked(repo: Repo) -> None:
    repo.schema(
        A,
        {
            "const": {"pattern": "["},
            "default": {"patternProperties": {"[": 1}},
            "properties": {"pattern": {"type": "string"}},
            "pattern": "^[a-z]+$",
            "patternProperties": {"^x-": {}},
        },
    )
    assert repo.codes() == []


def test_schema_with_a_malformed_pattern_is_not_used_for_validation(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.schema(A, {"properties": {"x": {"pattern": "["}}})
    repo.schema("schemas/b.schema.json", {"properties": {"y": {"$ref": "a.schema.json"}}})
    repo.schema("schemas/c.schema.json", {"items": {"$ref": "b.schema.json#/properties/y"}})
    repo.schema("schemas/d.schema.json", {"type": "object"})
    index = {name: f"schemas/{name}.schema.json" for name in "abcd"}
    repo.write_json("schemas/index.json", index)
    repo.diagnostics_table()
    repo.write("examples/valid/a/one.yaml", "x: text\n")
    repo.write("examples/valid/b/one.yaml", "y:\n  x: text\n")
    repo.write("examples/valid/c/one.yaml", "- x: text\n")
    repo.write("examples/valid/d/one.yaml", "x: text\n")
    target = tmp_path / "results.json"
    assert main(["--root", str(repo.root), "check", "--results", str(target)]) == 1
    out = capsys.readouterr()
    assert out.err == ""
    assert [line.split(" ")[0:2] for line in out.out.splitlines()[:-1]] == [
        ["examples/valid/a/one.yaml:", "PGE001"],
        ["examples/valid/b/one.yaml:", "PGE001"],
        ["examples/valid/c/one.yaml:", "PGE001"],
        [f"{A}#/properties/x/pattern:", "PGM001"],
        ["schemas/b.schema.json#/properties/y/$ref:", "PGM006"],
        ["schemas/c.schema.json#/items/$ref:", "PGM006"],
        ["schemas/index.json#/a:", "PGE002"],
        ["schemas/index.json#/b:", "PGE002"],
        ["schemas/index.json#/c:", "PGE002"],
    ]
    assert "refers to schemas/a.schema.json, which is not a valid schema" in out.out
    records = json.loads(target.read_text(encoding="utf-8"))
    assert {record["path"]: record["verdict"] for record in records} == {
        "examples/valid/a/one.yaml": "unevaluated",
        "examples/valid/b/one.yaml": "unevaluated",
        "examples/valid/c/one.yaml": "unevaluated",
        "examples/valid/d/one.yaml": "pass",
    }


def test_schema_whose_references_never_end_does_not_crash_validation(repo: Repo) -> None:
    repo.schema(
        A, {"$defs": {"loop": {"allOf": [{"$ref": "#/$defs/loop"}]}}, "$ref": "#/$defs/loop"}
    )
    repo.write_json("schemas/index.json", {"a": A})
    repo.diagnostics_table()
    repo.write("examples/valid/a/one.yaml", "x: text\n")
    (finding,) = repo.codes()
    assert finding.startswith("examples/valid/a/one.yaml#: PGE003 PGS021 ")


def test_identifier_that_is_not_a_uri_is_a_finding_not_a_crash(repo: Repo) -> None:
    repo.schema(A, {"$defs": {"x": {"$id": "http://[not-an-address"}}})
    repo.schema("schemas/b.schema.json", {"$id": "http://[not-an-address"})
    repo.schema("schemas/c.schema.json", {"$ref": "a.schema.json"})
    repo.write_json("schemas/index.json", {"a": A})
    assert repo.codes() == [
        f"{A}#/$defs/x/$id: PGM003 `$id` 'http://[not-an-address' is not a URI reference",
        "schemas/b.schema.json#/$id: PGM003 `$id` 'http://[not-an-address' is not a URI reference",
        "schemas/c.schema.json#/$ref: PGM006 `$ref` 'a.schema.json' does not resolve to a schema "
        "in this repository",
        f"schemas/index.json#/a: PGE002 '{A}' is not a valid schema file of this repository",
    ]
    assert repo.check().schemas == 3


def test_loading_the_same_schema_files_again_gives_the_same_outcome(repo: Repo) -> None:
    repo.schema("schemas/a.schema.json", {"type": "object", "additionalProperties": False})
    files = ["schemas/a.schema.json"]
    first, findings, count = load_schemas(repo.root, files)
    findings.append(Finding("x", Code.INTERNAL_ERROR, "changed by a caller"))
    again, unchanged, _ = load_schemas(repo.root, files)
    assert again is first
    assert (unchanged, count) == ([], 1)
    repo.schema("schemas/a.schema.json", {"type": "array", "additionalProperties": False})
    changed, _, _ = load_schemas(repo.root, files)
    assert changed is not first
    assert changed.schemas["schemas/a.schema.json"]["type"] == "array"
    # A file that cannot be read is not remembered: it is a finding each time.
    missing, problems, _ = load_schemas(repo.root, ["schemas/b.schema.json"])
    assert missing.schemas == {}
    assert [f.code for f in problems] == [Code.UNREADABLE]
    for index in range(10):
        repo.schema("schemas/a.schema.json", {"title": f"Sample {index}"})
        assert load_schemas(repo.root, files)[0].schemas["schemas/a.schema.json"]["title"] == (
            f"Sample {index}"
        )


def test_the_validator_asserts_every_format_the_checker_allows() -> None:
    assert frozenset(Draft202012Validator.FORMAT_CHECKER.checkers) >= SUPPORTED_FORMATS
