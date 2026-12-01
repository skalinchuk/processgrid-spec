"""The assertions of meaning: types that accept or reject values, cron times, references."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from authoring_checker import check_solution
from authoring_checker.assertions import CronError, assertion_problem, cron_times, released
from authoring_checker.instances import problem
from authoring_checker.task import Assertion

from .conftest import dump, write_task

INPUT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sampleId": {"type": "string", "pattern": "^S-[0-9]{6}$", "minLength": 8, "maxLength": 8},
        "hazardClass": {"type": "integer", "minimum": 0, "maximum": 4},
        "matrix": {"type": "string", "enum": ["blood", "soil"]},
        "takenAt": {"type": "string", "format": "date-time"},
        "volume": {
            "type": "number",
            "exclusiveMinimum": 0,
            "exclusiveMaximum": 10,
            "multipleOf": 0.1,
        },
        "tags": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "maxItems": 2,
            "uniqueItems": True,
        },
        "pair": {"type": "array", "prefixItems": [{"type": "string"}], "items": False},
        "note": {"type": ["string", "null"]},
        "kind": {"const": "sample"},
        "extra": {
            "type": "object",
            "additionalProperties": {"type": "integer"},
            "propertyNames": {"maxLength": 3},
        },
        "either": {"anyOf": [{"type": "string"}, {"type": "boolean"}]},
        "free": {},
    },
    "required": ["sampleId", "hazardClass"],
    "additionalProperties": False,
}
GOOD: dict[str, Any] = {"sampleId": "S-000101", "hazardClass": 4}


@pytest.mark.parametrize(
    "value",
    [
        GOOD,
        {**GOOD, "hazardClass": 0, "matrix": "soil", "takenAt": "2026-05-01T10:00:00.5+02:00"},
        {**GOOD, "hazardClass": 2.0, "volume": 0.3, "tags": ["a", "b"], "pair": ["x"]},
        {**GOOD, "note": None, "kind": "sample", "extra": {"abc": 1}, "either": True, "free": [1]},
    ],
)
def test_a_type_accepts(value: Any) -> None:
    assert problem(value, INPUT) is None


@pytest.mark.parametrize(
    ("value", "where", "reason"),
    [
        ({"hazardClass": 1}, "", "'sampleId' is required"),
        ({**GOOD, "sampleId": "S-00101"}, "/sampleId", "at least 8 characters"),
        ({**GOOD, "sampleId": "S-0001011"}, "/sampleId", "at most 8 characters"),
        ({**GOOD, "sampleId": "X-000101"}, "/sampleId", "pattern"),
        ({**GOOD, "hazardClass": 5}, "/hazardClass", "at most 4"),
        ({**GOOD, "hazardClass": -1}, "/hazardClass", "at least 0"),
        ({**GOOD, "hazardClass": 2.5}, "/hazardClass", "not integer"),
        ({**GOOD, "hazardClass": True}, "/hazardClass", "a boolean"),
        ({**GOOD, "matrix": "urine"}, "/matrix", "one of"),
        ({**GOOD, "takenAt": "yesterday"}, "/takenAt", "a date-time"),
        ({**GOOD, "volume": 0}, "/volume", "greater than 0"),
        ({**GOOD, "volume": 10}, "/volume", "less than 10"),
        ({**GOOD, "volume": 0.25}, "/volume", "multiple"),
        ({**GOOD, "tags": []}, "/tags", "at least 1 items"),
        ({**GOOD, "tags": ["a", "b", "c"]}, "/tags", "at most 2 items"),
        ({**GOOD, "tags": ["a", "a"]}, "/tags/1", "unique"),
        ({**GOOD, "tags": [1]}, "/tags/0", "not string"),
        ({**GOOD, "pair": ["x", "y"]}, "/pair/1", "no value"),
        ({**GOOD, "kind": "other"}, "/kind", "must be"),
        ({**GOOD, "extra": {"abcd": 1}}, "/extra/abcd", "not allowed"),
        ({**GOOD, "extra": {"a": "b"}}, "/extra/a", "not integer"),
        ({**GOOD, "either": 3}, "/either", "no branch"),
        ({**GOOD, "unknown": 1}, "/unknown", "not declared"),
    ],
)
def test_a_type_rejects(value: Any, where: str, reason: str) -> None:
    found = problem(value, INPUT)
    assert found is not None and found.pointer == where and reason in found.reason, found


@pytest.mark.parametrize(
    ("form", "good", "bad"),
    [
        ("date", "2026-02-28", "2026-13-01"),
        ("time", "10:00:00Z", "10:00"),
        ("duration", "PT1H30M", "1h"),
        ("email", "quinn.lab@example.com", "quinn"),
        ("uri", "https://example.com/a", "example.com"),
        ("uuid", "0b9d1a4e-3f7c-4a2b-9c1d-2e3f4a5b6c7d", "0b9d1a4e"),
        ("ipv4", "192.0.2.1", "256.0.0.1"),
        ("ipv6", "2001:db8::1", "2001-db8"),
        ("hostname", "models.example.com", "-bad-.example"),
    ],
)
def test_formats(form: str, good: str, bad: str) -> None:
    schema: dict[str, Any] = {"type": "string", "format": form}
    assert problem(good, schema) is None
    assert problem(bad, schema) is not None


def test_a_format_outside_the_profile_admits_no_value() -> None:
    found = problem("red", {"type": "string", "format": "colour"})
    assert found is not None and "not a format" in found.reason


def test_one_of_is_a_union() -> None:
    union: dict[str, Any] = {"oneOf": [{"type": "string"}, {"type": "boolean"}]}
    assert problem(True, union) is None
    assert problem(3, union) is not None


def test_the_type_null_and_a_record_without_members() -> None:
    assert problem(None, {"type": "null"}) is None
    assert problem({"a": 1}, {"type": "object", "additionalProperties": True}) is None
    assert problem(True, {"type": "boolean"}) is None


@pytest.mark.parametrize(
    ("expression", "same"),
    [
        ("15 6 * * 1,2,3,4,5", True),
        ("15 6 * 1-12 1-5", True),
        ("15 6 * */1 1-5", True),
        ("15 06 * * 1-5", True),
        ("15 6 * * 0-4", False),
        ("15 6 1-31 * 1-5", False),
        ("6 15 * * 1-5", False),
        ("15 6 * * *", False),
        ("15 6 1 * 1-5", False),
    ],
)
def test_cron_times(expression: str, same: bool) -> None:
    assert (cron_times(expression) == cron_times("15 6 * * 1-5")) is same


@pytest.mark.parametrize(
    "expression",
    [
        "15 6 * *",
        "15  6 * * 1-5",
        "60 6 * * *",
        "15 6 * * 7",
        "15 6 * * 5/2",
        "a b c d e",
        "0 0 * * 5-1",
    ],
)
def test_not_a_cron_expression(expression: str) -> None:
    with pytest.raises(CronError):
        cron_times(expression)


@pytest.mark.parametrize(
    ("reference", "same"),
    [
        ("log-sample@^1", True),
        ("log-sample@^1.0", True),
        ("log-sample@^1.0.0", True),
        ("log-sample@~1", True),
        ("log-sample@>=1.0.0 <2.0.0", True),
        ("log-sample@>=1.0.0 <2.0.0-0", True),
        ("log-sample@1.0.0", False),
        ("log-sample@^1.2", False),
        ("log-sample@^2", False),
        ("other@^1", False),
    ],
)
def test_references(reference: str, same: bool) -> None:
    assert (released(reference) == released("log-sample@^1")) is same


def test_a_reference_that_is_none() -> None:
    assert released("log-sample") is None
    assert released("log-sample@one") is None
    assert released("log-sample@>=2.0.0 <1.0.0") == ("log-sample", None)


def _assertion(op: str, pointer: str, value: Any) -> Assertion:
    return Assertion("a.yaml", pointer, op, value, "because")


def test_assertion_problems_of_each_kind() -> None:
    data: dict[str, Any] = {
        "a.yaml": {
            "input": {"$ref": "types.schema.json#/$defs/input"},
            "broken": {"$ref": "missing.schema.json"},
            "odd": {"type": "string", "format": "colour"},
            "cron": "15 6 * * 1-5",
            "uses": "log-sample@^1.0",
        },
        "types.schema.json": {"$defs": {"input": INPUT}},
    }

    def check(op: str, pointer: str, value: Any) -> str | None:
        return assertion_problem(_assertion(op, pointer, value), data)

    assert check("accepts", "/input", GOOD) is None
    assert "rejects" in str(check("accepts", "/input", {}))
    assert check("rejects", "/input", {}) is None
    assert "accepts" in str(check("rejects", "/input", GOOD))
    assert "does not resolve" in str(check("accepts", "/broken", 1))
    assert "not a format" in str(check("accepts", "/odd", "x"))
    assert "not a schema" in str(check("accepts", "/uses", "x"))
    assert "nothing is at" in str(check("accepts", "/none", 1))
    assert check("cron", "/cron", "15 6 * * 1,2,3,4,5") is None
    assert "other times" in str(check("cron", "/cron", "15 6 * * 0-4"))
    assert "five fields" in str(check("cron", "/uses", "15 6 * * 1-5"))
    assert "not a cron expression" in str(check("cron", "/input", "15 6 * * 1-5"))
    assert check("reference", "/uses", "log-sample@^1") is None
    assert "found" in str(check("reference", "/uses", "log-sample@^2"))
    assert "not a reference" in str(check("reference", "/input", "log-sample@^1"))
    assert "is not a reference" in str(check("reference", "/cron", "log-sample@^1"))


def test_a_task_with_assertions_of_meaning(tmp_path: Path) -> None:
    schema = {"type": "integer", "minimum": 0, "maximum": 4}
    task: dict[str, Any] = {
        "id": "t",
        "family": "create",
        "outputs": ["policies/p.yaml"],
        "checks": {
            "assertions": [
                {
                    "file": "policies/p.yaml",
                    "pointer": "/x",
                    "op": "accepts",
                    "value": 4,
                    "because": "Up to 4.",
                },
                {
                    "file": "policies/p.yaml",
                    "pointer": "/x",
                    "op": "rejects",
                    "value": 5,
                    "because": "Not 5.",
                },
            ]
        },
    }
    directory = write_task(tmp_path / "t", task, {})
    good = check_solution(directory, "cel", {"policies/p.yaml": dump({"x": schema})})
    assert good.checks["assertions"] is True
    bad = check_solution(directory, "cel", {"policies/p.yaml": dump({"x": {"type": "integer"}})})
    assert bad.checks["assertions"] is False
    assert any(d["code"] == "PGB002" and "Not 5" in str(d["message"]) for d in bad.diagnostics)


def test_equals_with_a_default() -> None:
    data: dict[str, Any] = {"a.yaml": {"overlap": "skip", "catchUp": "all"}}

    def check(pointer: str, value: Any, default: Any) -> str | None:
        assertion = Assertion("a.yaml", pointer, "equals", value, "b", True, default)
        return assertion_problem(assertion, data)

    assert check("/overlap", "skip", "skip") is None
    assert check("/jitter", "skip", "skip") is None
    assert check("/catchUp", "one", "skip") == 'found "all"'
    assert check("/missing", "one", "skip") == "nothing is at /missing"
