"""The lint of the control-API contract: each rule is seeded once into a copy of the contract."""

import copy
import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import openapi_spec_validator.validation.validators  # noqa: F401  # pyright: ignore[reportUnusedImport] - see below
import pytest

from pgspec.api import (
    CONTRACT_PATH,
    HTTP_CASES,
    INDEPENDENT_HTTP,
    REGISTRY_PATH,
    Contract,
    lint_contract,
    load_contract,
    operations_of,
    run_api,
    schema_errors,
)
from pgspec.cli import main
from pgspec.documents import JsonValue, load_document
from pgspec.findings import Code
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT, Repo

# The OpenAPI library is imported by `pgspec api` when it runs; it loads `ssl`, which cannot
# be imported while the fixture `no_network` has replaced `socket.socket`. Importing it here,
# before any fixture runs, loads it once; it still opens no socket, which the fixture checks.


def committed() -> dict[str, Any]:
    document = load_document(REPOSITORY_ROOT / CONTRACT_PATH)
    assert isinstance(document, dict)
    return copy.deepcopy(cast("dict[str, Any]", document))


def codes(document: dict[str, Any]) -> list[str]:
    contract = Contract(cast("dict[str, JsonValue]", document), operations_of(document))
    return sorted(finding.code.value for finding in lint_contract(REPOSITORY_ROOT, contract))


def test_the_committed_contract_has_no_finding_and_every_operation_is_counted(
    repository_schemas: SchemaSet,
) -> None:
    report = run_api(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), repository_schemas)
    assert report.findings == []
    assert report.operations == len(operations_of(committed())) >= 20
    assert report.cases >= 40
    assert report.requests >= report.cases
    assert report.independent >= 25
    assert report.independent_requests >= report.independent
    assert all(operation.operation_id for operation in operations_of(committed()))


def run_responses(document: dict[str, Any]) -> dict[str, Any]:
    return cast("dict[str, Any]", document["paths"]["/runs/{runId}"]["get"]["responses"])


def without_success(document: dict[str, Any]) -> None:
    del run_responses(document)["200"]


def without_errors(document: dict[str, Any]) -> None:
    for code in ("401", "403", "404"):
        del run_responses(document)[code]


def without_responses(document: dict[str, Any]) -> None:
    del document["paths"]["/runs/{runId}"]["get"]["responses"]


def without_operation_id(document: dict[str, Any]) -> None:
    del document["paths"]["/runs/{runId}"]["get"]["operationId"]


def with_duplicate_operation_id(document: dict[str, Any]) -> None:
    document["paths"]["/runs/{runId}"]["get"]["operationId"] = "listRuns"


def with_external_reference(document: dict[str, Any]) -> None:
    document["components"]["schemas"]["Cursor"] = {
        "description": "A cursor described elsewhere.",
        "$ref": "https://example.com/cursor.json",
    }


def with_missing_file(document: dict[str, Any]) -> None:
    document["components"]["schemas"]["Cursor"] = {
        "description": "A cursor described in a file that does not exist.",
        "$ref": "../schemas/absent.schema.json",
    }


def with_missing_component(document: dict[str, Any]) -> None:
    run_responses(document)["200"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/Absent"
    }


def with_other_version(document: dict[str, Any]) -> None:
    document["openapi"] = "3.0.3"


def with_structural_error(document: dict[str, Any]) -> None:
    run_responses(document)["200"]["description"] = 5


def with_error_without_diagnostics(document: dict[str, Any]) -> None:
    run_responses(document)["404"] = {"description": "Not found, without a body."}


def without_idempotency_key(document: dict[str, Any]) -> None:
    del document["paths"]["/runs/{runId}/cancel"]["post"]["parameters"]


def page_without_cursor(document: dict[str, Any]) -> None:
    parameters = document["paths"]["/runs"]["get"]["parameters"]
    parameters[:] = [p for p in parameters if p.get("$ref") != "#/components/parameters/Cursor"]


def undescribed_schema(document: dict[str, Any]) -> None:
    del document["components"]["schemas"]["Receipt"]["description"]


def undescribed_property(document: dict[str, Any]) -> None:
    del document["components"]["schemas"]["Receipt"]["properties"]["sequence"]["description"]
    del document["components"]["schemas"]["Receipt"]["properties"]["sequence"]["$ref"]
    document["components"]["schemas"]["Receipt"]["properties"]["sequence"]["type"] = "integer"


def undescribed_parameter(document: dict[str, Any]) -> None:
    del document["paths"]["/runs"]["get"]["parameters"][0]["description"]


def open_object(document: dict[str, Any]) -> None:
    del document["components"]["schemas"]["Receipt"]["additionalProperties"]


def without_operations(document: dict[str, Any]) -> None:
    document["paths"] = {}


def referenced_path_item(document: dict[str, Any]) -> dict[str, Any]:
    """Move the path item of a run into the components and refer to it from `paths`."""
    item = document["paths"]["/runs/{runId}"]
    document["components"]["pathItems"] = {"Run": item}
    document["paths"]["/runs/{runId}"] = {"$ref": "#/components/pathItems/Run"}
    return cast("dict[str, Any]", item["get"])


def path_item_by_reference(document: dict[str, Any]) -> None:
    referenced_path_item(document)


def referenced_path_item_without_operation_id(document: dict[str, Any]) -> None:
    del referenced_path_item(document)["operationId"]


def referenced_path_item_without_errors(document: dict[str, Any]) -> None:
    responses = referenced_path_item(document)["responses"]
    for code in ("401", "403", "404"):
        del responses[code]


def path_item_beside_its_reference(document: dict[str, Any]) -> None:
    referenced_path_item(document)
    document["paths"]["/runs/{runId}"]["post"] = {"responses": {}}


def path_item_in_another_file(document: dict[str, Any]) -> None:
    document["paths"]["/runs/{runId}"] = {"$ref": "../schemas/common/run.schema.json"}


def with_webhooks(document: dict[str, Any]) -> None:
    document["webhooks"] = {"runEnded": {"post": {"responses": {"200": {"description": "Ok."}}}}}


def with_callbacks(document: dict[str, Any]) -> None:
    operation = document["paths"]["/runs/{runId}/cancel"]["post"]
    operation["callbacks"] = {
        "ended": {
            "{$request.header.Callback-Url}": {
                "post": {"responses": {"200": {"description": "Ok."}}}
            }
        }
    }


def inline_open_response_schema(document: dict[str, Any]) -> None:
    run_responses(document)["200"]["content"]["application/json"]["schema"] = {
        "description": "A run, written inline.",
        "type": "object",
        "properties": {"runId": {"description": "The run.", "type": "string"}},
    }


def inline_request_schema_with_an_undescribed_property(document: dict[str, Any]) -> None:
    body = document["paths"]["/runs/{runId}/signals"]["post"]["requestBody"]
    body["content"]["application/json"]["schema"] = {
        "description": "A signal, written inline.",
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "additionalProperties": False,
    }


def open_schema_of_a_component_parameter(document: dict[str, Any]) -> None:
    document["components"]["parameters"]["Cursor"]["schema"] = {
        "type": "object",
        "properties": {"position": {"description": "Where the page starts.", "type": "string"}},
    }


def dynamic_reference_outside(document: dict[str, Any]) -> None:
    document["components"]["schemas"]["Cursor"] = {
        "description": "A cursor described elsewhere.",
        "$dynamicRef": "https://example.com/cursor.json",
    }


def with_schema_identifier(document: dict[str, Any]) -> None:
    document["components"]["schemas"]["Cursor"] = {
        "$id": "https://example.com/a/b/",
        "description": "A cursor whose references resolve against another base.",
        "$ref": "../schemas/common/run.schema.json",
    }


SEEDS: list[tuple[Callable[[dict[str, Any]], None], list[str]]] = [
    (without_success, ["PGO005"]),
    (without_errors, ["PGO006"]),
    (without_responses, ["PGO005", "PGO006"]),
    (without_operation_id, ["PGO004"]),
    (with_duplicate_operation_id, ["PGO002", "PGO004", "PGO004"]),
    (with_external_reference, ["PGO003"]),
    (with_missing_file, ["PGO003"]),
    (with_missing_component, ["PGO003"]),
    (with_other_version, ["PGO002", "PGO002"]),
    (with_structural_error, ["PGO002"]),
    (with_error_without_diagnostics, ["PGO007"]),
    (without_idempotency_key, ["PGO008"]),
    (page_without_cursor, ["PGO008"]),
    (undescribed_schema, ["PGO009"]),
    (undescribed_property, ["PGO009"]),
    (undescribed_parameter, ["PGO009"]),
    (open_object, ["PGO010"]),
    (without_operations, ["PGO001"]),
    (path_item_by_reference, []),
    (referenced_path_item_without_operation_id, ["PGO004"]),
    (referenced_path_item_without_errors, ["PGO006"]),
    (path_item_beside_its_reference, ["PGO011"]),
    (path_item_in_another_file, ["PGO011"]),
    (with_webhooks, ["PGO011"]),
    (with_callbacks, ["PGO011"]),
    (inline_open_response_schema, ["PGO010"]),
    (inline_request_schema_with_an_undescribed_property, ["PGO009"]),
    (open_schema_of_a_component_parameter, ["PGO010"]),
    (dynamic_reference_outside, ["PGO003"]),
    (with_schema_identifier, ["PGO011"]),
]


@pytest.mark.parametrize(("seed", "expected"), SEEDS, ids=[seed.__name__ for seed, _ in SEEDS])
def test_each_seeded_violation_is_reported(
    seed: Callable[[dict[str, Any]], None], expected: list[str]
) -> None:
    document = committed()
    seed(document)
    assert codes(document) == expected


def test_a_missing_contract_is_a_finding(tmp_path: Path) -> None:
    contract, findings = load_contract(tmp_path, [])
    assert contract is None
    assert [finding.code for finding in findings] == [Code.API_MISSING]


def test_a_contract_that_is_not_an_object_is_a_finding(tmp_path: Path) -> None:
    (tmp_path / "api").mkdir()
    (tmp_path / CONTRACT_PATH).write_text("- a list\n", encoding="utf-8")
    contract, findings = load_contract(tmp_path, [CONTRACT_PATH])
    assert contract is None
    assert [finding.code for finding in findings] == [Code.API_MISSING]


def test_a_contract_that_cannot_be_read_is_a_finding(tmp_path: Path) -> None:
    (tmp_path / "api").mkdir()
    (tmp_path / CONTRACT_PATH).write_text("a: [\n", encoding="utf-8")
    contract, findings = load_contract(tmp_path, [CONTRACT_PATH])
    assert contract is None
    assert [finding.code for finding in findings] == [Code.YAML_SYNTAX]


def test_the_command_prints_the_number_of_operations(capsys: pytest.CaptureFixture[str]) -> None:
    status = main(["--root", str(REPOSITORY_ROOT), "api"])
    last = capsys.readouterr().out.splitlines()[-1]
    count = len(operations_of(committed()))
    assert last.startswith(f"pgspec api: 0 findings; {count} operations, ")
    assert status == 0


def test_the_command_fails_on_a_missing_contract(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["--root", str(repo.root), "api"])
    output = capsys.readouterr().out
    assert status == 1
    assert "PGO001" in output
    assert "0 operations" in output.splitlines()[-1]


def test_the_codes_of_the_control_api_are_read_from_the_registry(
    repository_schemas: SchemaSet,
) -> None:
    report = run_api(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), repository_schemas)
    assert report.codes >= 12
    assert f"{report.codes} codes of the control API with a status" in report.summary()


@pytest.mark.parametrize("registry", [None, "a: [\n", "codes: {}\n", "- a list\n"])
def test_a_registry_without_the_codes_of_the_control_api_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, registry: str | None
) -> None:
    (tmp_path / "api").mkdir()
    (tmp_path / CONTRACT_PATH).write_bytes((REPOSITORY_ROOT / CONTRACT_PATH).read_bytes())
    files = [CONTRACT_PATH]
    if registry is not None:
        (tmp_path / "schemas" / "common").mkdir(parents=True)
        (tmp_path / REGISTRY_PATH).write_text(registry, encoding="utf-8")
        files.append(REGISTRY_PATH)
    report = run_api(tmp_path, files, repository_schemas)
    print(f"{report.codes} codes of the control API read")  # noqa: T201 - the count
    assert report.codes == 0
    assert any(
        finding.path == REGISTRY_PATH and finding.code == Code.API_MISSING
        for finding in report.findings
    )


def test_an_operation_of_a_referenced_path_item_is_where_the_reference_leads() -> None:
    document = committed()
    before = len(operations_of(document))
    referenced_path_item(document)
    operations = operations_of(document)
    print(f"{len(operations)} operations with a referenced path item")  # noqa: T201 - the count
    assert len(operations) == before
    run = next(op for op in operations if op.operation_id == "getRun")
    assert run.pointer == "/components/pathItems/Run/get"
    assert run.template == "/runs/{runId}"
    assert [p.get("name") for p in run.parameters] == ["runId"]


def malformed_parameter_collections(document: dict[str, Any]) -> None:
    """A path item whose parameters are an object, and an operation with a string among them."""
    document["paths"]["/versions"]["parameters"] = {}
    own = document["paths"]["/versions"]["get"]["parameters"]
    own.insert(0, "a parameter that is a string")


def parameter_that_resolves_to_nothing(document: dict[str, Any]) -> None:
    """A shared parameter whose reference names nothing, before the parameters of the path."""
    shared = document["paths"]["/versions/{kind}/{name}/{version}"]["parameters"]
    shared.insert(0, {"$ref": "#/components/parameters/Absent"})


@pytest.mark.parametrize(
    ("seed", "code"),
    [(malformed_parameter_collections, "PGO002"), (parameter_that_resolves_to_nothing, "PGO003")],
    ids=["malformed-parameter-collections", "parameter-that-resolves-to-nothing"],
)
def test_a_malformed_contract_is_a_finding_and_never_an_internal_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    seed: Callable[[dict[str, Any]], None],
    code: str,
) -> None:
    # The cases are checked after the lint of the contract found it malformed, so the checks
    # of the cases cannot assume a well-formed contract: each malformed part is a finding.
    root = tmp_path / "root"
    document = committed()
    seed(document)
    (root / "api").mkdir(parents=True)
    (root / CONTRACT_PATH).write_text(json.dumps(document), encoding="utf-8")
    shutil.copytree(REPOSITORY_ROOT / "schemas", root / "schemas")
    for directory in (HTTP_CASES, INDEPENDENT_HTTP):
        shutil.copytree(REPOSITORY_ROOT / directory, root / directory)
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    status = main(["--root", str(root), "api"])
    lines = capsys.readouterr().out.splitlines()
    print(lines[-1])  # noqa: T201 - the counts
    assert status == 1
    assert not any("internal error" in line or " PGT" in line for line in lines)
    assert any(line.startswith(CONTRACT_PATH) and f": {code} " in line for line in lines)
    # Each parameter keeps its own schema: a valid request of a case stays valid.
    assert not any(line.startswith(HTTP_CASES + "http-get-version.yaml") for line in lines)


# ------------------------------------------------------------------ schemas that stand alone

_EXAMPLE: JsonValue = {"state": "running"}
_DANGLING = "a schema whose reference '#/$defs/missing' resolves to no schema inside it"


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        # An optional property the example leaves out: validation never reaches it.
        (
            {"type": "object", "properties": {"note": {"$ref": "#/$defs/missing"}}},
            [_DANGLING],
        ),
        # A branch the example does not need: `anyOf` stops at the first that passes.
        ({"anyOf": [{"type": "object"}, {"$ref": "#/$defs/missing"}]}, [_DANGLING]),
        # Inside a definition no reference uses.
        ({"$defs": {"unused": {"$ref": "#/$defs/missing"}}, "type": "object"}, [_DANGLING]),
        # A reference to a place that is no schema.
        (
            {"$defs": {"n": {"type": "string"}}, "properties": {"a": {"$ref": "#/$defs/n/type"}}},
            ["a schema whose reference '#/$defs/n/type' resolves to no schema inside it"],
        ),
        # Valid local references, used or not, and a recursive definition.
        (
            {
                "$defs": {
                    "state": {"const": "running"},
                    "note": {"type": "string"},
                    "tree": {"type": "array", "items": {"$ref": "#/$defs/tree"}},
                },
                "type": "object",
                "properties": {
                    "state": {"$ref": "#/$defs/state"},
                    "note": {"$ref": "#/$defs/note"},
                    "children": {"$ref": "#/$defs/tree"},
                },
            },
            [],
        ),
    ],
)
def test_every_reference_of_a_schema_that_stands_alone_is_checked(
    schema: JsonValue, expected: list[str]
) -> None:
    """A dangling reference is an error whether or not validating the instance reaches it."""
    assert schema_errors(schema, _EXAMPLE) == expected
