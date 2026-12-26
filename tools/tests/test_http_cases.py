"""The http cases against the control-API contract, and the operations they cover.

Each check is seeded once into a copy of a committed case; the committed cases have none.
"""

import copy
import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from pgspec.api import (
    CONTRACT_PATH,
    HTTP_CASES,
    INDEPENDENT_HTTP,
    REGISTRY_PATH,
    Contract,
    load_contract,
    operations_of,
)
from pgspec.cli import main
from pgspec.coverage import (
    FORMAT_LIMITS,
    OperationCases,
    SuiteCase,
    operations_section,
    undercited_operations,
    unexplained_codes,
)
from pgspec.documents import JsonValue, load_document
from pgspec.findings import Code
from pgspec.generate import GenerationError
from pgspec.generate import _operations as generated_operations  # pyright: ignore[reportPrivateUsage]
from pgspec.http_cases import (
    ANY_HEADER,
    check_http_case,
    check_http_cases,
    check_independent_sequences,
    headers_read,
    is_independent_sequence,
    operation_outcomes,
    operations_cited,
)
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

Case = dict[str, Any]


@pytest.fixture(scope="module")
def contract(repository_schemas: SchemaSet) -> Contract:
    loaded, findings = load_contract(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    assert findings == []
    assert loaded is not None
    loaded.schemas = repository_schemas
    return loaded


def committed(name: str) -> Case:
    document = load_document(REPOSITORY_ROOT / HTTP_CASES / f"http-{name}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(cast("Case", document))


def codes_of(contract: Contract, case: Case) -> list[str]:
    findings, _count, _cited = check_http_case(contract, "case.yaml", cast("JsonValue", case))
    return sorted(finding.code.value for finding in findings)


def test_the_committed_cases_have_no_finding_and_are_counted(contract: Contract) -> None:
    findings, cases, requests = check_http_cases(
        REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), contract
    )
    assert findings == []
    assert cases >= 40
    assert requests >= cases


def test_no_http_case_is_a_finding(tmp_path: Path, contract: Contract) -> None:
    findings, cases, requests = check_http_cases(tmp_path, [], contract)
    assert (cases, requests) == (0, 0)
    assert [finding.code for finding in findings] == [Code.API_MISSING]


def test_the_committed_independent_sequences_have_no_finding_and_are_counted(
    contract: Contract,
) -> None:
    findings, sequences, requests = check_independent_sequences(
        REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), contract
    )
    assert findings == []
    assert sequences >= 25
    assert requests >= sequences


def test_no_independent_sequence_is_a_finding(tmp_path: Path, contract: Contract) -> None:
    suite_case = HTTP_CASES + "http-get-version.yaml"
    findings, sequences, requests = check_independent_sequences(tmp_path, [suite_case], contract)
    assert (sequences, requests) == (0, 0)
    assert [(finding.path, finding.code) for finding in findings] == [
        (INDEPENDENT_HTTP, Code.API_MISSING)
    ]


def test_the_http_scenarios_of_rollouts_are_independent_sequences() -> None:
    rollouts = "conformance/selftest/eval/independent/"
    assert is_independent_sequence(rollouts + "http-independent-canary-zero-percent.yaml")
    assert not is_independent_sequence(rollouts + "eval-independent-mean-one-third.yaml")
    assert not is_independent_sequence(rollouts + "decide-independent-shadow.yaml")
    assert not is_independent_sequence(rollouts + "README.md")
    assert not is_independent_sequence(rollouts + "nested/http-independent-x.yaml")


def test_a_wrong_assignment_in_an_http_scenario_of_rollouts_is_reported(
    tmp_path: Path, contract: Contract
) -> None:
    name = "conformance/selftest/eval/independent/http-independent-canary-zero-percent.yaml"
    case = cast("dict[str, Any]", load_document(REPOSITORY_ROOT / name))
    body = case["expect"]["responses"][0]["body"]
    body["schema"]["properties"]["process"]["const"]["version"] = "1.1.0"
    body["example"]["process"]["version"] = "1.1.0"
    (tmp_path / name).parent.mkdir(parents=True)
    (tmp_path / name).write_text(json.dumps(case), encoding="utf-8")
    findings, sequences, _ = check_independent_sequences(tmp_path, [name], contract)
    assert sequences == 1
    assert any(f.path == name and f.code is Code.CASE_RESPONSE_INVALID for f in findings), [
        f.render() for f in findings
    ]


def independent(name: str) -> Case:
    document = load_document(REPOSITORY_ROOT / INDEPENDENT_HTTP / f"http-independent-{name}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(cast("Case", document))


def test_an_unreadable_case_is_a_finding(tmp_path: Path, contract: Contract) -> None:
    path = HTTP_CASES + "http-broken.yaml"
    (tmp_path / HTTP_CASES).mkdir(parents=True)
    (tmp_path / path).write_text("key: [unclosed\n", encoding="utf-8")
    findings, cases, _requests = check_http_cases(tmp_path, [path], contract)
    assert cases == 1
    # The file cannot be read, and so the suite, which is that file alone, sends no request.
    assert [(finding.path, finding.code) for finding in findings] == [
        (path, Code.YAML_SYNTAX),
        (HTTP_CASES, Code.API_MISSING),
    ]


def first_request(case: Case) -> dict[str, Any]:
    return cast("dict[str, Any]", case["given"]["requests"][0])


def first_response(case: Case) -> dict[str, Any]:
    return cast("dict[str, Any]", case["expect"]["responses"][0])


def unknown_route(case: Case) -> None:
    first_request(case)["path"] = "/fictional"


def unknown_method(case: Case) -> None:
    first_request(case)["method"] = "DELETE"


def invalid_request_body(case: Case) -> None:
    first_request(case)["body"] = {"to": "released", "fictional": True}


def missing_request_body(case: Case) -> None:
    del first_request(case)["body"]


def body_for_an_operation_without_one(case: Case) -> None:
    first_request(case)["body"] = {}


def invalid_path_parameter(case: Case) -> None:
    first_request(case)["path"] = "/versions/process/sample-intake/one/transitions"


def path_with_an_authority(case: Case) -> None:
    # `//other/runs` names the host `other`; it is not the path `/runs` of the base URL.
    first_request(case)["path"] = "//other/runs"


def path_with_a_trailing_slash(case: Case) -> None:
    first_request(case)["path"] = "/runs/"


def path_with_an_empty_segment(case: Case) -> None:
    first_request(case)["path"] = "/versions/process//1.0.0"


def unknown_query_parameter(case: Case) -> None:
    first_request(case)["path"] = "/versions?fictional=1"


def invalid_query_parameter(case: Case) -> None:
    first_request(case)["path"] = "/versions?limit=0"


def outside_but_valid(case: Case) -> None:
    first_request(case)["body"] = {"to": "deprecated"}
    first_request(case)["outsideContract"] = "/body"


def outside_with_other_mistakes(case: Case) -> None:
    # The body is the part the case violates; the run and the query are mistakes besides.
    first_request(case)["path"] = "/runs/NOT%20A%20RUN/signals?bogus=1"


def outside_at_another_part(case: Case) -> None:
    # The body violates the contract, but the case names the query as the part it violates.
    first_request(case)["outsideContract"] = "/query/limit"


def outside_deeper_than_the_violation(case: Case) -> None:
    # The body lacks a required member: the violation is at /body, not inside /body/name.
    first_request(case)["outsideContract"] = "/body/name"


def outside_query_with_a_bad_body(case: Case) -> None:
    first_request(case)["body"] = {}


def undeclared_status(case: Case) -> None:
    first_response(case)["status"] = 418


def invalid_equal_body(case: Case) -> None:
    first_response(case)["body"]["value"]["state"] = "finished"


def equal_body_of_an_error(case: Case) -> None:
    first_response(case)["status"] = 404
    first_response(case)["body"] = {"match": "equal", "value": {"fictional": True}}


def diagnostics_of_a_success(case: Case) -> None:
    first_response(case)["body"] = {
        "match": "diagnostics",
        "diagnostics": [{"code": "PGA001", "pointer": "/path/kind"}],
    }


def diagnostics_without_a_body(case: Case) -> None:
    first_request(case)["path"] = "/environments/staging/triggers/label-stream/calls"
    first_request(case)["body"] = {"sampleId": "S-000001"}
    first_response(case)["body"] = {
        "match": "diagnostics",
        "diagnostics": [{"code": "PGA001", "pointer": "/path/trigger"}],
    }
    first_response(case)["status"] = 200


def invalid_diagnostic_code(case: Case) -> None:
    first_response(case)["body"]["diagnostics"][0]["code"] = "fictional"


def invalid_schema(case: Case) -> None:
    value = first_response(case)["body"]["value"]
    first_response(case)["body"] = {
        "match": "schema",
        "schema": {"type": "fictional"},
        "example": value,
    }


def schema_of_another_type(case: Case) -> None:
    # The operation answers with an object; the example, an object, fails the matcher.
    first_response(case)["body"]["schema"] = {"type": "string"}


def schema_and_example_of_another_type(case: Case) -> None:
    # Matcher and example agree with each other, and neither with the declared response.
    first_response(case)["body"]["schema"] = {"type": "string"}
    first_response(case)["body"]["example"] = "run-0101"


def schema_with_a_broken_reference(case: Case) -> None:
    first_response(case)["body"]["schema"] = {"$ref": "#/$defs/missing"}


def schema_with_a_dangling_reference_under_an_omitted_property(case: Case) -> None:
    # The example leaves the optional `note` out, so validating it never reaches the reference.
    first_response(case)["body"]["schema"]["properties"]["note"] = {"$ref": "#/$defs/missing"}


def schema_with_a_dangling_reference_on_an_unselected_branch(case: Case) -> None:
    # The example passes the first branch, so validating it never tries the second.
    body = first_response(case)["body"]
    body["schema"] = {"anyOf": [body["schema"], {"$ref": "#/$defs/missing"}]}


def event_data_with_a_dangling_reference_under_an_omitted_property(case: Case) -> None:
    properties = stream_events(case)[1]["data"]["schema"]["properties"]
    properties["note"] = {"$ref": "#/$defs/missing"}


def schema_with_a_reference_outside_it(case: Case) -> None:
    first_response(case)["body"]["schema"] = {"$ref": "run-summary.schema.json"}


def example_without_a_required_member(case: Case) -> None:
    # RunSummary requires `environment` and `startedAt`, which the matcher leaves unchecked.
    example = first_response(case)["body"]["example"]
    del example["environment"]
    del example["startedAt"]


def schema_without_an_example(case: Case) -> None:
    del first_response(case)["body"]["example"]


def json_matcher_on_an_event_stream(case: Case) -> None:
    # The value is a valid JSON body of the operation, but the response is an event stream.
    value = {"runId": "run-0101", "state": "completed", "output": {"labelId": "S-000303"}}
    first_response(case)["body"] = {"match": "equal", "value": value}


def media_type_the_response_does_not_declare(case: Case) -> None:
    first_response(case)["headers"] = {"content-type": "text/event-stream"}


def fewer_responses(case: Case) -> None:
    case["expect"]["responses"].pop()


def staging_store(case: Case) -> dict[str, Any]:
    return cast("dict[str, Any]", case["given"]["manifests"]["environments/staging.yaml"]["spec"])


def secret_store_removed(case: Case) -> None:
    del staging_store(case)["secretStore"]


def secret_store_removed_with_secrets_only(case: Case) -> None:
    del staging_store(case)["secretStore"]
    del case["given"]["environments"][0]["secretValues"]


def secrets_of_an_unknown_environment(case: Case) -> None:
    case["given"]["environments"][0]["name"] = "nowhere"


def header_against_its_pattern(case: Case) -> None:
    first_request(case)["headers"] = {"idempotency-key": "apply label 7"}


def undeclared_header(case: Case) -> None:
    first_request(case)["headers"] = {"idempotency-kee": "apply-label-7"}


def signature_header_of_no_trigger(case: Case) -> None:
    headers = first_request(case)["headers"]
    headers["x-other-signature"] = headers.pop("x-courier-signature")


def lims_notify(case: Case) -> dict[str, Any]:
    return cast("dict[str, Any]", case["given"]["manifests"]["triggers/lims-notify.yaml"]["spec"])


def header_the_filter_does_not_read(case: Case) -> None:
    headers = first_request(case)["headers"]
    headers["x-lims-other"] = headers.pop("x-lims-event")


def filter_that_reads_no_header(case: Case) -> None:
    lims_notify(case)["filter"] = "${ trigger.payload.sampleId != '' }"


def header_read_by_a_trigger_of_another_type(case: Case) -> None:
    # The trigger reads the header in its filter, but is no webhook trigger, so nothing
    # can send it the header: an api trigger has no filter and no headers in its context.
    lims_notify(case)["type"] = "api"


def receipt_without_a_run_that_names_one(case: Case) -> None:
    first_response(case)["body"]["value"] = {"started": False, "runId": "run-0101"}


def receipt_with_a_run_that_names_none(case: Case) -> None:
    first_response(case)["body"]["value"] = {"started": True}


def gate_result_of_no_version(case: Case) -> None:
    case["given"]["registry"]["gateResults"][0]["digest"] = "sha256:" + "0" * 64


def accept_of_no_declared_media_type(case: Case) -> None:
    first_request(case)["headers"] = {"accept": "text/html"}


def code_under_another_status(case: Case) -> None:
    # PGA003, a run that has ended, is answered with 409, never with 404.
    first_response(case)["body"]["diagnostics"][0]["code"] = "PGA003"


def code_under_another_status_and_pointer(case: Case) -> None:
    # PGA011 is answered with 401 at /headers.
    first_response(case)["body"]["diagnostics"][0]["code"] = "PGA011"


def code_at_another_pointer(case: Case) -> None:
    first_response(case)["body"]["diagnostics"][0]["pointer"] = "/body"


def success_of_a_rejected_body(case: Case) -> None:
    # The body lacks `version`, which the case marks; a host rejects it, never moves the channel.
    case["expect"]["responses"][0] = {"status": 200}


def success_of_a_rejected_limit(case: Case) -> None:
    first_request(case)["path"] = "/versions?limit=0"
    first_request(case)["outsideContract"] = "/query/limit"


def other_status_of_a_rejected_query(case: Case) -> None:
    # A query parameter outside the contract is rejected with 400; listVersions declares 403.
    first_response(case)["status"] = 403


def earlier_failure_of_an_authenticated_request(case: Case) -> None:
    first_request(case)["earlierFailure"] = "authentication"


def unauthenticated_without_an_earlier_failure(case: Case) -> None:
    del first_request(case)["as"]
    case["expect"]["responses"][0] = {
        "status": 401,
        "body": {
            "match": "diagnostics",
            "diagnostics": [{"code": "PGA011", "pointer": "/headers"}],
        },
    }


def earlier_failure_without_a_mark(case: Case) -> None:
    first_request(case)["earlierFailure"] = "signature"


def signature_failure_of_an_authenticated_operation(case: Case) -> None:
    first_request(case)["earlierFailure"] = "signature"
    case["expect"]["responses"][0] = {
        "status": 401,
        "body": {
            "match": "diagnostics",
            "diagnostics": [{"code": "PGA011", "pointer": "/headers"}],
        },
    }


def first_diagnostic(case: Case) -> dict[str, Any]:
    return cast("dict[str, Any]", first_response(case)["body"]["diagnostics"][0])


def api_code_with_a_source(case: Case) -> None:
    # A source made the check skip the pointer PGA011 has; a code of the area A has none.
    first_diagnostic(case)["source"] = "ghost.yaml"
    first_diagnostic(case)["pointer"] = "/spec"


def api_code_with_another_severity(case: Case) -> None:
    # PGA011 is an error; as a warning, the body also holds no diagnostic of severity error.
    first_diagnostic(case)["severity"] = "warning"


def api_code_of_another_status_in_an_equal_body(case: Case) -> None:
    # A complete PGA011, answered with 401, under the 404 of a version that does not exist.
    diagnostic = {"code": "PGA011", "severity": "error", "pointer": "/headers", "message": "No."}
    first_response(case)["body"] = {"match": "equal", "value": {"diagnostics": [diagnostic]}}


def warning_only_in_an_equal_body(case: Case) -> None:
    diagnostic = {"code": "PGV024", "severity": "warning", "pointer": "/path/kind", "message": "?"}
    first_response(case)["body"] = {"match": "equal", "value": {"diagnostics": [diagnostic]}}


def warning_only_in_a_diagnostics_body(case: Case) -> None:
    first_response(case)["body"]["diagnostics"] = [{"code": "PGV024", "pointer": "/path/kind"}]


def code_outside_the_registry(case: Case) -> None:
    first_diagnostic(case)["code"] = "PGA099"
    first_diagnostic(case)["severity"] = "error"


def source_of_no_manifest_of_the_request(case: Case) -> None:
    first_diagnostic(case)["source"] = "processes/ghost.yaml"


def error_without_a_body(case: Case) -> None:
    del first_response(case)["body"]


def stream_events(case: Case) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", first_response(case)["stream"]["events"])


def empty_stream(case: Case) -> None:
    stream_events(case).clear()


def stream_ending_before_the_final_event(case: Case) -> None:
    stream_events(case).pop()


def event_data_against_the_event_schema(case: Case) -> None:
    # A step.scheduled without its kind: the matcher and the example agree, the schema does not.
    data = stream_events(case)[1]["data"]
    del data["schema"]["properties"]["kind"]
    data["schema"]["required"].remove("kind")
    del data["example"]["kind"]


def event_data_against_its_matcher(case: Case) -> None:
    stream_events(case)[3]["data"]["example"]["output"] = {"labelId": "S-000000"}


def event_of_no_type_of_the_history(case: Case) -> None:
    stream_events(case)[1]["event"] = "step.fictional"


def event_data_matched_by_diagnostics(case: Case) -> None:
    stream_events(case)[2]["data"] = {
        "match": "diagnostics",
        "diagnostics": [{"code": "PGA001", "pointer": "/path/trigger"}],
    }


def event_data_without_an_example(case: Case) -> None:
    del stream_events(case)[0]["data"]["example"]


def equal_event_data_of_another_type(case: Case) -> None:
    value = dict(stream_events(case)[3]["data"]["example"], type="run.failed")
    stream_events(case)[3]["data"] = {"match": "equal", "value": value}


def stream_of_a_response_that_is_not_a_stream(case: Case) -> None:
    del first_response(case)["headers"]


Seed = Callable[[Case], None]
SEEDS: list[tuple[str, Seed, list[str]]] = [
    ("transition-version-deprecates-a-released-version", unknown_route, ["PGC011"]),
    ("transition-version-deprecates-a-released-version", unknown_method, ["PGC011"]),
    ("transition-version-deprecates-a-released-version", invalid_request_body, ["PGC012"]),
    ("transition-version-deprecates-a-released-version", missing_request_body, ["PGC012"]),
    ("transition-version-deprecates-a-released-version", invalid_path_parameter, ["PGC012"]),
    # Marked, it also expects a success, which a request outside the contract never gets.
    ("transition-version-deprecates-a-released-version", outside_but_valid, ["PGC012", "PGC013"]),
    ("transition-version-deprecates-a-released-version", undeclared_status, ["PGC013"]),
    ("signal-run-without-name", outside_with_other_mistakes, ["PGC012", "PGC012"]),
    ("apply-manifests-idempotency-key-replays-the-answer", header_against_its_pattern, ["PGC012"]),
    ("apply-manifests-idempotency-key-replays-the-answer", undeclared_header, ["PGC012"]),
    ("deliver-webhook-signed-starts-a-run", signature_header_of_no_trigger, ["PGC012"]),
    (
        "deliver-webhook-retry-reads-the-headers-its-filter-reads",
        header_the_filter_does_not_read,
        ["PGC012"],
    ),
    # Every one of the four deliveries sends the header that the filter no longer reads.
    (
        "deliver-webhook-retry-reads-the-headers-its-filter-reads",
        filter_that_reads_no_header,
        ["PGC012", "PGC012", "PGC012", "PGC012"],
    ),
    (
        "deliver-webhook-retry-reads-the-headers-its-filter-reads",
        header_read_by_a_trigger_of_another_type,
        ["PGC012", "PGC012", "PGC012", "PGC012"],
    ),
    ("get-version", accept_of_no_declared_media_type, ["PGC012"]),
    ("deliver-webhook-filtered-out", receipt_without_a_run_that_names_one, ["PGC013"]),
    ("move-channel-one-result-two-policies", gate_result_of_no_version, ["PGC015"]),
    ("deliver-webhook-filtered-out", receipt_with_a_run_that_names_none, ["PGC013"]),
    ("get-run-history-does-not-exist", code_under_another_status, ["PGC013"]),
    (
        "get-run-history-does-not-exist",
        code_under_another_status_and_pointer,
        ["PGC013", "PGC013"],
    ),
    ("cancel-run-that-has-ended", code_at_another_pointer, ["PGC013"]),
    # The query is rejected with 400, and the case expects 422.
    ("signal-run-without-name", outside_at_another_part, ["PGC012", "PGC012", "PGC013"]),
    ("signal-run-without-name", outside_deeper_than_the_violation, ["PGC012", "PGC012"]),
    ("list-versions-limit-out-of-range", outside_query_with_a_bad_body, ["PGC012"]),
    ("transition-version-deprecates-a-released-version", invalid_equal_body, ["PGC013"]),
    ("transition-version-deprecates-a-released-version", fewer_responses, ["PGC013"]),
    ("get-version", body_for_an_operation_without_one, ["PGC012"]),
    ("list-versions-in-order", unknown_query_parameter, ["PGC012"]),
    ("list-runs-in-order", path_with_an_authority, ["PGC011"]),
    ("list-runs-in-order", path_with_a_trailing_slash, ["PGC011"]),
    ("get-version", path_with_an_empty_segment, ["PGC011"]),
    ("move-channel-without-version", success_of_a_rejected_body, ["PGC013"]),
    ("list-versions-in-order", success_of_a_rejected_limit, ["PGC013"]),
    ("list-versions-limit-out-of-range", other_status_of_a_rejected_query, ["PGC013"]),
    ("signal-run-without-name", earlier_failure_of_an_authenticated_request, ["PGC012", "PGC013"]),
    ("signal-run-without-name", unauthenticated_without_an_earlier_failure, ["PGC012"]),
    ("get-version", earlier_failure_without_a_mark, ["PGC012"]),
    (
        "signal-run-without-name",
        signature_failure_of_an_authenticated_operation,
        ["PGC012"],
    ),
    ("list-versions-in-order", invalid_query_parameter, ["PGC012"]),
    ("get-version", equal_body_of_an_error, ["PGC013"]),
    ("get-version", diagnostics_of_a_success, ["PGC013"]),
    ("get-version", invalid_schema, ["PGC013"]),
    ("call-api-trigger-async", schema_of_another_type, ["PGC013"]),
    ("call-api-trigger-async", schema_and_example_of_another_type, ["PGC013"]),
    ("call-api-trigger-async", schema_with_a_broken_reference, ["PGC013"]),
    ("call-api-trigger-async", schema_with_a_reference_outside_it, ["PGC013"]),
    (
        "call-api-trigger-async",
        schema_with_a_dangling_reference_under_an_omitted_property,
        ["PGC013"],
    ),
    (
        "call-api-trigger-async",
        schema_with_a_dangling_reference_on_an_unselected_branch,
        ["PGC013"],
    ),
    (
        "call-api-trigger-streaming",
        event_data_with_a_dangling_reference_under_an_omitted_property,
        ["PGC013"],
    ),
    ("call-api-trigger-async", example_without_a_required_member, ["PGC013"]),
    ("call-api-trigger-async", schema_without_an_example, ["PGC013"]),
    ("call-api-trigger-streaming", json_matcher_on_an_event_stream, ["PGC013"]),
    ("get-version", media_type_the_response_does_not_declare, ["PGC013"]),
    ("call-api-trigger-streaming", empty_stream, ["PGC013"]),
    ("call-api-trigger-streaming", stream_ending_before_the_final_event, ["PGC013"]),
    ("call-api-trigger-streaming", event_data_against_the_event_schema, ["PGC013"]),
    ("call-api-trigger-streaming", event_data_against_its_matcher, ["PGC013"]),
    ("call-api-trigger-streaming", event_of_no_type_of_the_history, ["PGC013"]),
    ("call-api-trigger-streaming", event_data_matched_by_diagnostics, ["PGC013"]),
    ("call-api-trigger-streaming", event_data_without_an_example, ["PGC013"]),
    ("call-api-trigger-streaming", equal_event_data_of_another_type, ["PGC013"]),
    ("call-api-trigger-streaming", stream_of_a_response_that_is_not_a_stream, ["PGC013"]),
    ("get-version-not-authenticated", api_code_with_a_source, ["PGC013", "PGC013"]),
    ("get-version-not-authenticated", api_code_with_another_severity, ["PGC013", "PGC013"]),
    ("get-version-does-not-exist", api_code_of_another_status_in_an_equal_body, ["PGC013"]),
    ("get-version-does-not-exist", warning_only_in_an_equal_body, ["PGC013"]),
    ("get-version-does-not-exist", warning_only_in_a_diagnostics_body, ["PGC013"]),
    ("get-version-does-not-exist", code_outside_the_registry, ["PGC013"]),
    ("get-version-does-not-exist", error_without_a_body, ["PGC013"]),
    ("apply-manifests-same-version-other-digest", source_of_no_manifest_of_the_request, ["PGC013"]),
    ("call-api-trigger-streaming", diagnostics_without_a_body, ["PGC013"]),
    # A code that is not a code: the error body is invalid, and holds no diagnostic of the registry.
    ("get-version-does-not-exist", invalid_diagnostic_code, ["PGC013", "PGC013"]),
    ("deliver-webhook-signed-starts-a-run", secret_store_removed, ["PGC014"]),
    ("deliver-webhook-signed-starts-a-run", secret_store_removed_with_secrets_only, ["PGC014"]),
    ("deliver-webhook-without-signature", secret_store_removed, ["PGC014"]),
    ("deliver-webhook-signed-starts-a-run", secrets_of_an_unknown_environment, ["PGC014"]),
]


@pytest.mark.parametrize(
    ("name", "seed", "expected"), SEEDS, ids=[seed.__name__ for _name, seed, _ in SEEDS]
)
def test_each_seeded_violation_is_reported(
    contract: Contract, name: str, seed: Seed, expected: list[str]
) -> None:
    case = committed(name)
    assert codes_of(contract, case) == []
    seed(case)
    found = codes_of(contract, case)
    print(f"{len(found)} findings for {seed.__name__} in {name}")  # noqa: T201 - the count
    assert found == expected


def test_a_matcher_with_a_valid_local_reference_has_no_finding(contract: Contract) -> None:
    """A reference that resolves to a schema inside the matcher is no finding, whether or not
    validating the example reaches it."""
    case = committed("call-api-trigger-async")
    body = first_response(case)["body"]
    schema = body["schema"]
    schema["$defs"] = {"state": {"const": "running"}, "note": {"type": "string"}}
    schema["properties"]["state"] = {"$ref": "#/$defs/state"}
    schema["properties"]["note"] = {"$ref": "#/$defs/note"}
    assert codes_of(contract, case) == []


def test_a_dangling_reference_is_reported_as_an_unusable_matcher(contract: Contract) -> None:
    """The finding names the reference, at the schema of the matcher, once."""
    case = committed("call-api-trigger-async")
    schema_with_a_dangling_reference_under_an_omitted_property(case)
    findings, _count, _cited = check_http_case(contract, "case.yaml", cast("JsonValue", case))
    assert [(f.code.value, f.pointer) for f in findings] == [
        ("PGC013", "/expect/responses/0/body/schema")
    ]
    assert "reference '#/$defs/missing' resolves to no schema inside it" in findings[0].message


def test_a_header_the_operation_requires_is_missing(contract: Contract) -> None:
    case = committed("apply-manifests-idempotency-key-replays-the-answer")
    requiring = copy.deepcopy(contract)
    parameters = cast("dict[str, Any]", requiring.document["components"])["parameters"]
    parameters["IdempotencyKey"]["required"] = True
    requiring.operations = operations_of(requiring.document)
    assert codes_of(requiring, case) == []
    del first_request(case)["headers"]
    found = codes_of(requiring, case)
    print(f"{len(found)} findings for a missing required header")  # noqa: T201 - the count
    assert found == ["PGC012"]


def requiring_the_limit(contract: Contract) -> Contract:
    """A copy of the contract in which the query parameter `limit` is required."""
    requiring = copy.deepcopy(contract)
    parameters = cast("dict[str, Any]", requiring.document["components"])["parameters"]
    parameters["Limit"]["required"] = True
    requiring.operations = operations_of(requiring.document)
    requiring._registry = None  # pyright: ignore[reportPrivateUsage]
    return requiring


def test_a_required_query_parameter_that_is_omitted_is_reported(contract: Contract) -> None:
    requiring = requiring_the_limit(contract)
    case = committed("list-versions-in-order")
    assert codes_of(contract, case) == []
    found = codes_of(requiring, case)
    print(f"{len(found)} findings for an omitted required query parameter")  # noqa: T201
    assert found == ["PGC012"]
    first_request(case)["path"] = "/versions?limit=2"
    assert codes_of(requiring, case) == []


def test_an_omitted_required_parameter_marked_outside_the_contract_is_expected(
    contract: Contract,
) -> None:
    requiring = requiring_the_limit(contract)
    case = committed("list-versions-in-order")
    first_request(case)["outsideContract"] = "/query/limit"
    case["expect"]["responses"][0] = {
        "status": 400,
        "body": {"match": "diagnostics", "diagnostics": [{"code": "PGS001", "pointer": "/query"}]},
    }
    found = codes_of(requiring, case)
    print(f"{len(found)} findings for an omitted parameter marked outside the contract")  # noqa: T201
    assert found == []
    # The same mark on a contract that does not require it names a part that validates.
    assert codes_of(contract, case) == ["PGC012"]


def test_an_earlier_failure_that_the_case_names_is_expected(contract: Contract) -> None:
    case = committed("signal-run-without-name")
    unauthenticated_without_an_earlier_failure(case)
    first_request(case)["earlierFailure"] = "authentication"
    found = codes_of(contract, case)
    print(f"{len(found)} findings for a named earlier failure")  # noqa: T201 - the count
    assert found == []


def test_a_rejected_request_never_counts_as_a_success(contract: Contract) -> None:
    case = committed("list-versions-in-order")
    success_of_a_rejected_limit(case)
    outcomes = operation_outcomes(contract, cast("JsonValue", case))
    print(f"{len(outcomes)} outcomes of a rejected request")  # noqa: T201 - the count
    assert outcomes == [("listVersions", None)]
    case = committed("move-channel-without-version")
    success_of_a_rejected_body(case)
    assert operation_outcomes(contract, cast("JsonValue", case)) == [("moveChannel", None)]
    assert operation_outcomes(
        contract, cast("JsonValue", committed("move-channel-without-version"))
    ) == [("moveChannel", 422)]


def test_a_case_is_checked_against_a_path_item_the_contract_refers_to(contract: Contract) -> None:
    moved = copy.deepcopy(contract)
    document = cast("dict[str, Any]", moved.document)
    item = document["paths"]["/runs/{runId}/signals"]
    document["components"]["pathItems"] = {"Signals": item}
    document["paths"]["/runs/{runId}/signals"] = {"$ref": "#/components/pathItems/Signals"}
    moved.operations = operations_of(moved.document)
    moved._registry = None  # pyright: ignore[reportPrivateUsage]
    case = committed("signal-run-without-name")
    assert codes_of(moved, case) == []
    outside_with_other_mistakes(case)
    assert codes_of(moved, case) == ["PGC012", "PGC012"]


def test_a_case_that_is_not_an_object_has_no_request_and_is_a_finding(
    contract: Contract,
) -> None:
    # This test expected no finding for a list: a case that sends no request was counted as a
    # case that passed, so a suite of such files reported success with zero requests.
    findings, count, cited = check_http_case(contract, "case.yaml", [])
    assert (count, cited) == (0, [])
    assert [finding.code for finding in findings] == [Code.API_MISSING]


@pytest.mark.parametrize("document", [{}, {"given": {"requests": []}}, {"given": {}}])
def test_a_case_without_a_request_is_a_finding(contract: Contract, document: Case) -> None:
    findings, count, _cited = check_http_case(contract, "case.yaml", cast("JsonValue", document))
    print(f"{len(findings)} findings for a case without a request")  # noqa: T201 - the count
    assert count == 0
    assert Code.API_MISSING in [finding.code for finding in findings]


EMPTY_DATA = ["[]\n", "{}\n"]


@pytest.mark.parametrize("text", EMPTY_DATA, ids=["list", "object"])
@pytest.mark.parametrize("directory", [HTTP_CASES, INDEPENDENT_HTTP], ids=["suite", "independent"])
def test_readable_but_empty_cases_fail_the_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], directory: str, text: str
) -> None:
    root = tmp_path / "root"
    for path in (CONTRACT_PATH, REGISTRY_PATH):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPOSITORY_ROOT / path, root / path)
    # The other directory holds a committed case, so that only ``directory`` is empty.
    other, name = (
        (INDEPENDENT_HTTP, "http-independent-start-run.yaml")
        if directory == HTTP_CASES
        else (HTTP_CASES, "http-get-version.yaml")
    )
    (root / other).mkdir(parents=True)
    shutil.copyfile(REPOSITORY_ROOT / other / name, root / other / name)
    (root / directory).mkdir(parents=True, exist_ok=True)
    (root / directory / "http-empty.yaml").write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    status = main(["--root", str(root), "api"])
    output = capsys.readouterr().out
    print(output.splitlines()[-1])  # noqa: T201 - the counts
    assert status == 1
    named = [line for line in output.splitlines() if line.startswith(f"{directory}http-empty")]
    assert any("PGO001" in line and "sends no request" in line for line in named)
    assert f"{directory}: PGO001" in output
    assert "send no request" in output
    assert "0 requests of 1 " in output.splitlines()[-1]


def test_the_operations_a_case_cites_are_listed_once_in_order(contract: Contract) -> None:
    case = committed("apply-manifests-idempotency-key-replays-the-answer")
    assert operations_cited(contract, cast("JsonValue", case)) == ["applyManifests"]
    case = committed("validate-manifests-valid")
    assert operations_cited(contract, cast("JsonValue", case)) == [
        "validateManifests",
        "listVersions",
    ]
    assert operations_cited(contract, cast("JsonValue", [])) == []


def test_an_operation_without_a_success_and_a_failure_is_undercited() -> None:
    operations = {
        "a": OperationCases(["x", "y"], ["x"], ["y"]),
        "b": OperationCases(["x"], ["x"], []),
        "c": OperationCases([], [], []),
        "d": OperationCases(["x", "y"], ["x", "y"], []),
        "e": OperationCases(["x", "y"], [], ["x", "y"]),
        "f": OperationCases(["x"], ["x"], ["x"]),
    }
    undercited = undercited_operations(operations)
    print(f"{len(undercited)} of {len(operations)} operations undercited")  # noqa: T201 - the count
    assert undercited == [
        "b (no case that fails)",
        "c (no case that succeeds, no case that fails)",
        "d (no case that fails)",
        "e (no case that succeeds)",
    ]
    section = operations_section({"a": operations["a"], "c": operations["c"]})
    assert "| `a` | 2 | 1 | 1 | `x`, `y` |" in section
    assert "| `c` | 0 | 0 | 0 | none |" in section
    assert operations_section({}) == ""


def test_the_outcomes_of_a_case_are_paired_with_its_requests(contract: Contract) -> None:
    case = committed("apply-manifests-idempotency-key-replays-the-answer")
    outcomes = operation_outcomes(contract, cast("JsonValue", case))
    assert outcomes == [("applyManifests", 200), ("applyManifests", 200), ("applyManifests", 422)]
    assert operation_outcomes(contract, cast("JsonValue", [])) == []


def suite_copy(tmp_path: Path, keep: Callable[[str], bool]) -> Path:
    root = tmp_path / "root"
    (root / "api").mkdir(parents=True)
    shutil.copyfile(REPOSITORY_ROOT / CONTRACT_PATH, root / CONTRACT_PATH)
    (root / HTTP_CASES).mkdir(parents=True)
    for path in (REPOSITORY_ROOT / HTTP_CASES).iterdir():
        if keep(path.name):
            shutil.copyfile(path, root / HTTP_CASES / path.name)
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    subprocess.run(["git", "add", "--all"], cwd=root, check=True)
    return root


def test_the_generator_maps_every_operation_to_its_cases(tmp_path: Path) -> None:
    root = suite_copy(tmp_path, lambda _name: True)
    from pgspec.generate import _suite  # pyright: ignore[reportPrivateUsage]  # noqa: PLC0415

    files = list_files(root)
    operations = generated_operations(root, files, _suite(root, files, None))
    assert len(operations) >= 20
    assert all(len(cases.cases) >= 2 for cases in operations.values())
    assert all(cases.successes and cases.failures for cases in operations.values())
    print(f"{len(operations)} operations, each with a success and a failure")  # noqa: T201


def test_the_generator_fails_on_an_operation_with_fewer_than_two_cases(tmp_path: Path) -> None:
    # Only the cases named http-cancel-run* send a request to cancelRun.
    root = suite_copy(tmp_path, lambda name: not name.startswith("http-cancel-run"))
    from pgspec.generate import _suite  # pyright: ignore[reportPrivateUsage]  # noqa: PLC0415

    files = list_files(root)
    with pytest.raises(GenerationError, match="cancelRun"):
        generated_operations(root, files, _suite(root, files, None))


def test_the_generator_fails_on_an_operation_whose_cases_all_succeed(tmp_path: Path) -> None:
    # cancelRun keeps two cases, but neither expects a failure.
    root = suite_copy(tmp_path, lambda name: name != "http-cancel-run-that-has-ended.yaml")
    twin = (root / HTTP_CASES / "http-cancel-run.yaml").read_text(encoding="utf-8")
    twin = twin.replace("id: http-cancel-run\n", "id: http-cancel-run-twin\n", 1)
    (root / HTTP_CASES / "http-cancel-run-twin.yaml").write_text(twin, encoding="utf-8")
    subprocess.run(["git", "add", "--all"], cwd=root, check=True)
    from pgspec.generate import _suite  # pyright: ignore[reportPrivateUsage]  # noqa: PLC0415

    files = list_files(root)
    with pytest.raises(GenerationError, match=r"cancelRun \(no case that fails\)"):
        generated_operations(root, files, _suite(root, files, None))


def test_the_generator_has_no_operations_without_the_contract(tmp_path: Path) -> None:
    assert generated_operations(tmp_path, [], []) == {}


def test_the_generator_fails_on_a_contract_that_is_not_an_object(tmp_path: Path) -> None:
    (tmp_path / "api").mkdir()
    (tmp_path / CONTRACT_PATH).write_text("- a list\n", encoding="utf-8")
    with pytest.raises(GenerationError, match="not an object"):
        generated_operations(tmp_path, [CONTRACT_PATH], [])


def test_a_secret_outside_the_prefix_of_a_shared_store_is_no_finding(contract: Contract) -> None:
    case = committed("deliver-webhook-signed-starts-a-run")
    staging_store(case)["secretStore"]["prefix"] = "lab/staging"
    assert codes_of(contract, case) == []


def matcher_without_the_severity(case: Case) -> None:
    # The matcher requires a diagnostic at /query/cursor, but no longer one of severity error.
    contains = first_response(case)["body"]["schema"]["properties"]["diagnostics"]["contains"]
    del contains["properties"]["severity"]
    contains["required"].remove("severity")


INDEPENDENT_SEEDS: list[tuple[str, Seed, list[str]]] = [
    ("not-authenticated", api_code_with_a_source, ["PGC013", "PGC013"]),
    ("not-authenticated", api_code_with_another_severity, ["PGC013", "PGC013"]),
    ("list-versions-forged-cursor", matcher_without_the_severity, ["PGC013"]),
    ("list-versions-forged-cursor", error_without_a_body, ["PGC013"]),
]


@pytest.mark.parametrize(
    ("name", "seed", "expected"),
    INDEPENDENT_SEEDS,
    ids=[f"{name}-{seed.__name__}" for name, seed, _ in INDEPENDENT_SEEDS],
)
def test_each_seeded_error_expectation_of_an_independent_sequence_is_reported(
    tmp_path: Path, contract: Contract, name: str, seed: Seed, expected: list[str]
) -> None:
    case = independent(name)
    path = INDEPENDENT_HTTP + f"http-independent-{name}.yaml"
    (tmp_path / INDEPENDENT_HTTP).mkdir(parents=True)
    (tmp_path / path).write_text(json.dumps(case), encoding="utf-8")
    findings, _sequences, _requests = check_independent_sequences(tmp_path, [path], contract)
    assert findings == []
    seed(case)
    (tmp_path / path).write_text(json.dumps(case), encoding="utf-8")
    findings, _sequences, _requests = check_independent_sequences(tmp_path, [path], contract)
    found = sorted(finding.code.value for finding in findings)
    print(f"{len(found)} findings for {seed.__name__} in {name}")  # noqa: T201 - the count
    assert found == expected


@pytest.mark.parametrize(
    ("seed", "expected"),
    [
        (unknown_route, ["PGC011"]),
        (invalid_request_body, ["PGC012"]),
        (undeclared_status, ["PGC013"]),
        (fewer_responses, ["PGC013"]),
    ],
    ids=["unknown-route", "invalid-body", "undeclared-status", "fewer-responses"],
)
def test_each_seeded_violation_of_an_independent_sequence_is_reported(
    tmp_path: Path, contract: Contract, seed: Seed, expected: list[str]
) -> None:
    case = independent("transition-not-in-table")
    seed(case)
    path = INDEPENDENT_HTTP + "http-independent-seeded.yaml"
    (tmp_path / INDEPENDENT_HTTP).mkdir(parents=True)
    (tmp_path / path).write_text(json.dumps(case), encoding="utf-8")
    findings, sequences, _requests = check_independent_sequences(tmp_path, [path], contract)
    assert sequences == 1
    print(f"{len(findings)} findings for {seed.__name__}")  # noqa: T201 - the count
    assert sorted(finding.code.value for finding in findings) == expected
    assert {finding.path for finding in findings} == {path}


def test_every_uncovered_code_of_the_control_api_has_a_written_reason() -> None:
    registry = {
        "PGA001": {"reportedBy": "engine"},
        "PGA002": {"reportedBy": "engine"},
        "PGA013": {"reportedBy": "engine"},
        "PGV999": {"reportedBy": "engine"},
    }
    expecting = SuiteCase(
        "http-a",
        "p",
        {
            "id": "http-a",
            "type": "http",
            "expect": {
                "responses": [
                    {
                        "status": 404,
                        "body": {"match": "diagnostics", "diagnostics": [{"code": "PGA001"}]},
                    }
                ]
            },
        },
    )
    limits = {"PGA002": "a reason", "PGA001": "a stale reason", "PGA077": "a code of nothing"}
    problems = unexplained_codes([expecting], cast("Any", registry), {}, limits)
    print(f"{len(problems)} problems with the reasons of uncovered codes")  # noqa: T201
    assert problems == [
        "PGA001 is expected by a case, but is listed as not expressible",
        "PGA013 is expected by no case and has no reason written for it",
        "PGA077 is listed as not expressible, but is no code of the registry",
    ]


def test_the_committed_reasons_cover_the_codes_of_the_control_api_without_a_case() -> None:
    assert sorted(FORMAT_LIMITS) == ["PGA002", "PGA012"]


def test_the_generator_fails_on_a_code_of_the_control_api_without_a_reason(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    shutil.copytree(
        REPOSITORY_ROOT,
        root,
        ignore=shutil.ignore_patterns(".git", ".venv", ".verify-logs", "benchmarks"),
    )
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    registry = json.loads((root / REGISTRY_PATH).read_text(encoding="utf-8"))
    registry["codes"]["PGA013"] = dict(registry["codes"]["PGA012"], title="A new code")
    (root / REGISTRY_PATH).write_text(json.dumps(registry), encoding="utf-8")
    from pgspec.generate import generate  # noqa: PLC0415 - as the other tests of the generator

    with pytest.raises(GenerationError, match="PGA013 is expected by no case and has no reason"):
        generate(root)


def test_the_report_writes_the_reason_of_each_code_without_a_case() -> None:
    report = (REPOSITORY_ROOT / "conformance" / "COVERAGE.md").read_text(encoding="utf-8")
    for code in FORMAT_LIMITS:
        assert f"| `{code}` | not expressible in the case format: " in report
    assert "not covered yet" not in report


HEADER_READINGS: list[tuple[dict[str, Any], set[str]]] = [
    ({"filter": '${ trigger.headers["X-Lims-Event"] == "a" }'}, {"x-lims-event"}),
    ({"filter": "${ trigger.headers['x-one'] == trigger.headers.x_two }"}, {"x-one", "x_two"}),
    ({"input": {"event": {"name": "${ trigger.headers.source }"}}}, {"source"}),
    ({"input": ["${ trigger . headers [ 'x-spaced' ] }"]}, {"x-spaced"}),
    ({"filter": '${ "x-a" in trigger.headers }'}, {ANY_HEADER}),
    ({"filter": "${ trigger.headers.size() > 0 }"}, {ANY_HEADER}),
    ({"input": {"all": "${ trigger.headers }"}}, {ANY_HEADER}),
    (
        {"filter": '${ trigger.headers.x_a == "1" && trigger.headers.exists(h, true) }'},
        {"x_a", ANY_HEADER},
    ),
    (
        {"filter": "${ trigger.payload.urgent }", "input": {"id": "${ trigger.payload.id }"}},
        set(),
    ),
    ({}, set()),
]


@pytest.mark.parametrize(("spec", "expected"), HEADER_READINGS)
def test_the_header_fields_a_webhook_trigger_reads(
    spec: dict[str, Any], expected: set[str]
) -> None:
    assert headers_read(cast("JsonValue", spec)) == expected


def test_a_filter_that_reads_every_header_admits_any_header(contract: Contract) -> None:
    case = committed("deliver-webhook-retry-reads-the-headers-its-filter-reads")
    lims_notify(case)["filter"] = "${ trigger.headers.size() > 0 }"
    first_request(case)["headers"]["x-anything"] = "1"
    assert codes_of(contract, case) == []
