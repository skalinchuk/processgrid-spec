"""The server of the protocol, with the engine installed in this environment."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from collections.abc import Callable
from decimal import Decimal
from typing import Any, cast

import pytest

from authoring_backend_processgrid.server import answer, dumps, loads, main, serve

INPUT = {
    "type": "object",
    "properties": {"n": {"type": "integer"}},
    "required": ["n"],
    "additionalProperties": False,
}
OUTPUT = {
    "type": "object",
    "properties": {"double": {"type": "integer"}},
    "required": ["double"],
    "additionalProperties": False,
}
PROCESS = {
    "apiVersion": "processgrid/v1alpha1",
    "kind": "Process",
    "metadata": {"name": "p", "version": "1.0.0"},
    "spec": {
        "input": INPUT,
        "output": OUTPUT,
        "start": "done",
        "steps": {"done": {"kind": "end", "output": {"double": "${ input.n * 2 }"}}},
    },
}
VALID = {"manifests": {"processes/p.yaml": PROCESS}}


def _changed(change: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
    """The valid package with its process changed."""
    package = cast("dict[str, Any]", json.loads(json.dumps(VALID)))
    change(package["manifests"]["processes/p.yaml"]["spec"])
    return package


INVALID = _changed(lambda spec: spec.update(start="missing"))


def _ask(function: str, given: object = None) -> dict[str, object]:
    line = json.dumps({"id": 1, "function": function, "given": given})
    return answer(line)


def test_numbers_with_a_fraction_are_decimals_and_written_back_exactly() -> None:
    value = loads('{"a": 0.1, "b": 2, "c": 1e3, "d": [true, null, "x"]}')
    assert value == {"a": Decimal("0.1"), "b": 2, "c": Decimal("1E+3"), "d": [True, None, "x"]}
    assert dumps(value) == '{"a":0.1,"b":2,"c":1E+3,"d":[true,null,"x"]}'
    assert dumps(("é",)) == '["é"]'


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity"), object()])
def test_what_is_not_json_data_is_not_written(value: object) -> None:
    with pytest.raises(TypeError):
        dumps(value)


def test_describe_names_the_installed_engine() -> None:
    found = _ask("describe")
    assert found["id"] == 1
    result = found["result"]
    assert isinstance(result, dict)
    assert result["engine"] == "processgrid"
    assert isinstance(result["version"], str)


def test_validate_finds_a_valid_package_valid() -> None:
    assert _ask("validate", VALID) == {
        "id": 1,
        "result": {"outcome": "valid", "diagnostics": []},
    }


def test_validate_gives_the_diagnostics_of_an_invalid_package() -> None:
    assert _ask("validate", INVALID) == {
        "id": 1,
        "result": {
            "outcome": "invalid",
            "diagnostics": [
                {
                    "code": "PGV030",
                    "severity": "error",
                    "pointer": "/spec/start",
                    "source": "processes/p.yaml",
                    "message": "No step is named 'missing'.",
                    "fix": {"description": "Name an existing step: 'done'."},
                }
            ],
        },
    }


def test_scopes_gives_the_places_of_expressions_with_their_variables() -> None:
    assert _ask("scopes", VALID) == {
        "id": 1,
        "result": [
            {
                "manifest": "processes/p.yaml",
                "pointer": "/spec/steps/done/output",
                "variables": {
                    "input": INPUT,
                    "steps": {
                        "type": "object",
                        "properties": {},
                        "required": [],
                        "additionalProperties": False,
                    },
                },
                "requires": None,
                "form": "manifest-string",
            }
        ],
    }


def test_scopes_of_a_package_without_expressions_is_empty() -> None:
    package = _changed(lambda spec: spec["steps"]["done"].pop("output"))
    assert _ask("scopes", package) == {"id": 1, "result": []}


def _as_files(package: dict[str, Any]) -> dict[str, Any]:
    """The package given wholly as files: no manifest embedded, each one a file of YAML text."""
    files = {name: json.dumps(manifest) for name, manifest in package["manifests"].items()}
    return {"manifests": {}, "files": files}


def test_a_package_given_as_files_is_validated_as_files() -> None:
    assert _ask("validate", _as_files(VALID))["result"] == {"outcome": "valid", "diagnostics": []}
    found = cast("dict[str, Any]", _ask("validate", _as_files(INVALID))["result"])
    assert found["outcome"] == "invalid"
    assert {d["source"] for d in found["diagnostics"]} == {"processes/p.yaml"}


def test_the_rest_of_a_given_as_files_goes_with_it() -> None:
    given = {**_as_files(VALID), "now": "2026-02-30T00:00:00Z"}
    error = cast("dict[str, object]", _ask("validate", given)["error"])
    assert error["kind"] == "rejected"
    assert "now" in str(error["message"])


def test_scopes_of_a_package_given_as_files_names_the_file() -> None:
    [place, *_] = cast("list[dict[str, Any]]", _ask("scopes", _as_files(VALID))["result"])
    assert place["manifest"] == "processes/p.yaml"


def test_an_empty_package_of_files_is_rejected() -> None:
    error = cast("dict[str, object]", _ask("validate", {"manifests": {}, "files": {}})["error"])
    assert error["kind"] == "rejected"


def test_evaluate_gives_the_value_with_decimals_exact() -> None:
    given = {
        "language": "cel",
        "expression": "x == 0.1",
        "variables": {"x": {"type": {"type": "number"}, "value": 0.1}},
    }
    line = json.dumps({"id": 2, "function": "evaluate", "given": given})
    found = answer(line)
    assert found == {
        "id": 2,
        "result": {"outcome": "value", "value": True, "type": {"type": "boolean"}},
    }


def test_admits_decides_a_value_against_a_type_with_its_diagnostics() -> None:
    schema = {
        "type": "object",
        "properties": {"code": {"type": "string", "pattern": "^(a+)+$"}},
        "required": ["code"],
    }
    assert _ask("admits", {"schema": schema, "value": {"code": "aaa"}}) == {
        "id": 1,
        "result": {"valid": True, "diagnostics": []},
    }
    # A pattern that takes a backtracking matcher exponential time is decided at once.
    found = _ask("admits", {"schema": schema, "value": {"code": "a" * 64 + "!"}})
    result = cast("dict[str, Any]", found["result"])
    assert result["valid"] is False
    assert [(d["code"], d["pointer"]) for d in result["diagnostics"]] == [("PGS014", "/code")]


def test_admits_compares_numbers_exactly() -> None:
    line = (
        '{"id": 1, "function": "admits", "given": {"schema": {"type": "number", '
        '"minimum": 1.0000000000000001}, "value": %s}}'
    )
    assert cast("dict[str, Any]", answer(line % "1")["result"])["valid"] is False
    assert cast("dict[str, Any]", answer(line % "1.0000000000000001")["result"])["valid"] is True


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"schema": {}}, "an object of a schema and a value"),
        ({"schema": {}, "value": 1, "other": 2}, "an object of a schema and a value"),
        ([1], "an object of a schema and a value"),
        ({"schema": "string", "value": 1}, "an object or a boolean"),
        ({"schema": {"$ref": "#/$defs/missing"}, "value": 1}, "cannot decide"),
    ],
)
def test_admits_rejects_what_is_not_a_type_and_a_value(given: object, message: str) -> None:
    error = cast("dict[str, object]", _ask("admits", given)["error"])
    assert error["kind"] == "rejected"
    assert message in str(error["message"])


def test_admits_with_a_boolean_schema() -> None:
    assert cast("dict[str, Any]", _ask("admits", {"schema": True, "value": 1})["result"])["valid"]
    refused = cast("dict[str, Any]", _ask("admits", {"schema": False, "value": 1})["result"])
    assert refused["valid"] is False


def test_a_given_the_case_format_rejects_is_reported_as_rejected() -> None:
    error = cast("dict[str, object]", _ask("evaluate", {"language": "cel"})["error"])
    assert error["kind"] == "rejected"


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("not json", "not JSON"),
        ("[1]", "a request is an object"),
        ('{"id": 3, "function": "run"}', "unknown function 'run'"),
    ],
)
def test_a_line_that_is_not_a_request_is_answered_with_an_error(line: str, message: str) -> None:
    error = cast("dict[str, object]", answer(line)["error"])
    assert error["kind"] == "request"
    assert message in str(error["message"])


def test_serve_answers_every_line_in_order_and_counts_them() -> None:
    source = io.StringIO('{"id": 1, "function": "describe"}\n\n{"id": 2, "function": "x"}\n')
    sink = io.StringIO()
    assert serve(source, sink) == 2
    lines = sink.getvalue().splitlines()
    assert [cast("dict[str, object]", json.loads(line))["id"] for line in lines] == [1, 2]


def test_the_command_serves_standard_input() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "authoring_backend_processgrid.server"],
        input='{"id": 5, "function": "describe"}\n',
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(completed.stdout)["id"] == 5


def test_main_serves_standard_input_in_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    source = io.TextIOWrapper(io.BytesIO(b'{"id": 6, "function": "describe"}\n'))
    sink = io.TextIOWrapper(io.BytesIO(), write_through=True)
    monkeypatch.setattr(sys, "stdin", source)
    monkeypatch.setattr(sys, "stdout", sink)
    assert main() == 0
    sink.seek(0)
    assert json.loads(sink.read())["id"] == 6
