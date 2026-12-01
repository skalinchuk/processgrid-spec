"""The types the checked package declares, not the task's types, give expressions their scope."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from authoring_checker import check_solution
from authoring_checker.instances import problem

from .conftest import LANGUAGES, assert_diagnostics, dump, write_task

TRIGGER = "triggers/alarms.yaml"
PROCESS = "processes/alarm.yaml"
STRING: Any = {"type": "string"}

PREFIX = {
    "cel": '${ trigger.payload.code.startsWith("TEMP-") }',
    "jsonata": '${ $substring(trigger.payload.code, 0, 5) = "TEMP-" }',
    "jmespath": "${ starts_with(trigger.payload.code, 'TEMP-') }",
}


def record(**properties: Any) -> Any:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def trigger(language: str, code: Any) -> str:
    return dump(
        {
            "apiVersion": "processgrid/v1alpha1",
            "kind": "Trigger",
            "metadata": {"name": "alarms"},
            "spec": {
                "type": "event",
                "target": {"process": "alarm", "channel": "stable"},
                "topic": "lab.alarms",
                "payload": record(code=code),
                "filter": PREFIX[language],
            },
        }
    )


def alarm_process() -> str:
    return dump(
        {
            "apiVersion": "processgrid/v1alpha1",
            "kind": "Process",
            "metadata": {"name": "alarm", "version": "1.0.0"},
            "spec": {
                "input": record(code=STRING),
                "output": {},
                "start": "done",
                "steps": {"done": {"kind": "end", "output": {}}},
            },
        }
    )


def case(code: str, expect: bool) -> Any:
    return {
        "scope": {"trigger": {"payload": {"code": code}, "topic": "lab.alarms"}},
        "expect": expect,
    }


def trigger_task(tmp_path: Path) -> Path:
    entry: Any = {
        "file": TRIGGER,
        "pointer": "/spec/filter",
        "types": {"trigger": record(payload=record(code=STRING), topic=STRING)},
        "cases": [case("TEMP-HIGH", True), case("DOOR-OPEN", False)],
    }
    data: Any = {
        "id": "t",
        "family": "create",
        "title": "A trigger task",
        "expressions": True,
        "outputs": [TRIGGER],
        "checks": {"behaviour": [entry]},
    }
    return write_task(tmp_path / "task", data, {f"start/{PROCESS}": alarm_process()})


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_trigger_whose_payload_fits_the_cases_is_solved(tmp_path: Path, language: str) -> None:
    result = check_solution(trigger_task(tmp_path), language, {TRIGGER: trigger(language, STRING)})
    assert result.diagnostics == ()
    assert result.solved


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_declared_payload_that_contradicts_the_cases_is_not_solved(
    tmp_path: Path, language: str
) -> None:
    text = trigger(language, {"type": "integer"})
    result = check_solution(trigger_task(tmp_path), language, {TRIGGER: text})
    assert_diagnostics(list(result.diagnostics))
    assert not result.solved
    assert result.checks["behaviour"] is False
    found = [d for d in result.diagnostics if d["code"] == "PGB005"]
    if language == "cel":
        # CEL sees the contradiction already, in the type of `startsWith`'s receiver.
        assert result.checks["validity"] is False
    else:
        assert len(found) == 1
        assert found[0]["source"] == TRIGGER
        assert found[0]["pointer"] == "/spec/filter"
        assert "trigger.payload.code" in str(found[0]["message"])
        assert "not integer" in str(found[0]["message"])


def process_task(tmp_path: Path, given: Any) -> Path:
    entry: Any = {
        "file": PROCESS,
        "pointer": "/spec/steps/done/output/code",
        "types": {"input": record(code=given)},
        "cases": [{"scope": {"input": {"code": "TEMP-1"}}, "expect": "TEMP-1"}],
    }
    data: Any = {
        "id": "t",
        "family": "create",
        "title": "A process task",
        "expressions": True,
        "outputs": [PROCESS],
        "checks": {"behaviour": [entry]},
    }
    return write_task(tmp_path / "task", data, {})


def process_text(code: Any) -> str:
    return dump(
        {
            "apiVersion": "processgrid/v1alpha1",
            "kind": "Process",
            "metadata": {"name": "alarm", "version": "1.0.0"},
            "spec": {
                "input": record(code=code),
                "output": {},
                "start": "done",
                "steps": {"done": {"kind": "end", "output": {"code": "${ input.code }"}}},
            },
        }
    )


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_task_types_do_not_override_the_input_type_of_a_process(
    tmp_path: Path, language: str
) -> None:
    directory = process_task(tmp_path, STRING)
    assert check_solution(directory, language, {PROCESS: process_text(STRING)}).solved
    result = check_solution(directory, language, {PROCESS: process_text({"type": "integer"})})
    assert_diagnostics(list(result.diagnostics))
    assert not result.solved
    assert [(d["code"], d["pointer"]) for d in result.diagnostics] == [
        ("PGB005", "/spec/steps/done/output/code")
    ]


@pytest.mark.parametrize(
    ("value", "schema", "where"),
    [
        (1, {"type": "string"}, ""),
        ({"a": 1}, record(a={"type": "integer", "minimum": 2}), "/a"),
        ({"a": 1}, record(), "/a"),
        ({}, record(a=STRING), ""),
        ([1, 2, 2], {"type": "array", "uniqueItems": True}, "/2"),
        ([1, "x"], {"type": "array", "items": {"type": "integer"}}, "/1"),
        ([1], {"type": "array", "prefixItems": [STRING]}, "/0"),
        ([], {"type": "array", "minItems": 1}, ""),
        ([1, 2], {"type": "array", "maxItems": 1}, ""),
        ("ab", {"type": "string", "pattern": "^a$"}, ""),
        ("", {"type": "string", "minLength": 1}, ""),
        ("ab", {"type": "string", "maxLength": 1}, ""),
        (0.3, {"type": "number", "multipleOf": 0.2}, ""),
        (5, {"type": "number", "exclusiveMaximum": 5}, ""),
        (5, {"type": "number", "exclusiveMinimum": 5}, ""),
        (6, {"type": "number", "maximum": 5}, ""),
        ("c", {"type": "string", "enum": ["a", "b"]}, ""),
        ("c", {"const": "a"}, ""),
        (1.5, {"type": "integer"}, ""),
        (True, {"type": "number"}, ""),
        (None, {"anyOf": [STRING, {"type": "integer"}]}, ""),
        ({"x": 1}, {"anyOf": [record(x=STRING)]}, "/x"),
        ({"X": 1}, {"type": "object", "propertyNames": {"pattern": "^[a-z]+$"}}, "/X"),
        (1, False, ""),
    ],
)
def test_values_that_are_not_valid(value: Any, schema: Any, where: str) -> None:
    found = problem(value, schema)
    assert found is not None
    assert found.pointer == where


@pytest.mark.parametrize(
    ("value", "schema"),
    [
        (1, {}),
        (2.0, {"type": "integer", "multipleOf": 2}),
        (0.4, {"type": "number", "multipleOf": 0.2}),
        ({"a": 1, "b": "x"}, {"type": "object", "additionalProperties": True}),
        ({"a": 1}, {"type": "object", "additionalProperties": {"type": "integer"}}),
        ([1, "x"], {"type": "array", "prefixItems": [{"type": "integer"}], "items": STRING}),
        (None, {"type": ["string", "null"]}),
        ("a", {"anyOf": [{"type": "integer"}, STRING]}),
        (1, {"$ref": "#/$defs/x"}),
        ({}, record()),
        ([[1], [2]], {"type": "array", "uniqueItems": True}),
        (False, {"type": "boolean"}),
    ],
)
def test_values_that_are_valid(value: Any, schema: Any) -> None:
    assert problem(value, schema) is None
