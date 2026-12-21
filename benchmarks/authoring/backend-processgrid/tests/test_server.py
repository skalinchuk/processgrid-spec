"""The server of the protocol, with the engine installed in this environment."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from decimal import Decimal
from typing import cast

import pytest

from authoring_backend_processgrid.server import answer, dumps, loads, main, serve

DECIDING = {
    "manifests": {
        "processes/p.yaml": {
            "apiVersion": "processgrid/v1alpha1",
            "kind": "Process",
            "metadata": {"name": "p", "version": "1.0.0"},
            "spec": {"start": "done", "steps": {"done": {"kind": "end"}}},
        }
    }
}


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


def test_validate_gives_the_outcome_and_the_diagnostics() -> None:
    result = _ask("validate", DECIDING)["result"]
    assert isinstance(result, dict)
    assert result["outcome"] in ("valid", "invalid")
    assert isinstance(result["diagnostics"], list)


def test_scopes_gives_the_places_of_expressions() -> None:
    assert isinstance(_ask("scopes", DECIDING)["result"], list)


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
