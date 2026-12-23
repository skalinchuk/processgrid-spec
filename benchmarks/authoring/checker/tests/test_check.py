"""Checking a solution: validity, assertions and behaviour, on small tasks written here."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from authoring_checker import check_solution
from authoring_checker.check import CheckResult

from .conftest import TASKS, assert_diagnostics, dump

OUT = "processes/p.yaml"


def manifest(output: dict[str, Any], *, steps: dict[str, Any] | None = None) -> str:
    return dump(
        {
            "apiVersion": "processgrid/v1alpha1",
            "kind": "Process",
            "metadata": {"name": "p", "version": "1.0.0"},
            "spec": {
                "input": {
                    "type": "object",
                    "properties": {
                        "n": {"type": "integer"},
                        "name": {"type": "string"},
                        "note": {"type": "string"},
                    },
                    "required": ["n", "name"],
                    "additionalProperties": False,
                },
                "output": {},
                "start": "done",
                "steps": steps or {"done": {"kind": "end", "output": output}},
            },
        }
    )


def task(tmp_path: Path, checks: dict[str, Any], **extra: Any) -> Path:
    directory = tmp_path / "task"
    directory.mkdir(parents=True, exist_ok=True)
    data = {
        "id": "t",
        "family": "create",
        "title": "A test task",
        "expressions": True,
        "outputs": [OUT],
        "checks": checks,
        **extra,
    }
    (directory / "task.yaml").write_text(dump(data), encoding="utf-8")
    return directory


def check(directory: Path, text: str, language: str = "cel") -> CheckResult:
    result = check_solution(directory, language, {OUT: text})
    assert_diagnostics(list(result.diagnostics))
    return result


def codes(result: CheckResult) -> list[str]:
    return [str(d["code"]) for d in result.diagnostics]


def behaviour(pointer: str, *cases: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"behaviour": [{"file": OUT, "pointer": pointer, "cases": list(cases), **extra}]}


def test_inexpressible_language_is_not_solved(tmp_path: Path) -> None:
    directory = task(tmp_path, {}, inexpressible=["jmespath"])
    result = check(directory, manifest({}), "jmespath")
    assert not result.solved
    assert codes(result) == ["PGB006"]


def test_missing_output_and_unknown_language(tmp_path: Path) -> None:
    directory = task(tmp_path, {})
    result = check_solution(directory, "cel", {})
    assert codes(result) == ["PGB001"]
    assert result.checks["validity"] is False
    with pytest.raises(ValueError, match="unknown language"):
        check_solution(directory, "python", {})


@pytest.mark.parametrize(
    ("text", "code"),
    [("a: 1\na: 2\n", "PGV002"), ("a: [\n", "PGV001"), ("a: !!int x\n", "PGV003")],
)
def test_unreadable_files(tmp_path: Path, text: str, code: str) -> None:
    directory = task(
        tmp_path,
        {"assertions": [{"file": OUT, "pointer": "/a", "op": "exists", "because": "Needed"}]},
    )
    result = check(directory, text)
    assert codes(result) == [code]
    assert result.checks == {"validity": False, "assertions": False, "behaviour": True}
    assert "Line" in str(result.diagnostics[0]["message"])


def test_schema_violation_is_reported_with_its_file(tmp_path: Path) -> None:
    directory = task(tmp_path, behaviour("/spec/steps/done/output/x", {"scope": {}, "expect": 1}))
    result = check(directory, manifest({"x": "${ 1 }"}).replace("version: 1.0.0", "version: one"))
    assert codes(result) == ["PGS014"] or codes(result)[0].startswith("PGS")
    assert result.checks["behaviour"] is False


ASSERTIONS: list[tuple[dict[str, Any], bool]] = [
    ({"pointer": "/kind", "op": "equals", "value": "Process"}, True),
    ({"pointer": "/kind", "op": "equals", "value": "Skill"}, False),
    ({"pointer": "/nothing", "op": "exists"}, False),
    ({"pointer": "/nothing", "op": "absent"}, True),
    ({"pointer": "/kind", "op": "absent"}, False),
    ({"pointer": "/spec/input/required", "op": "contains", "value": "n"}, True),
    ({"pointer": "/spec/input/required", "op": "contains", "value": "x"}, False),
    ({"pointer": "/kind", "op": "contains", "value": "Proc"}, True),
    ({"pointer": "/metadata", "op": "contains", "value": {"name": "p"}}, False),
    ({"pointer": "/spec/start", "op": "contains", "value": 1}, False),
    ({"pointer": "/spec/input/type", "op": "contains", "value": 1}, False),
    ({"pointer": "/apiVersion", "op": "matches", "value": "^processgrid/v[0-9]+"}, True),
    ({"pointer": "/apiVersion", "op": "matches", "value": "^v1"}, False),
    ({"pointer": "/metadata", "op": "matches", "value": "x"}, False),
    ({"pointer": "/spec/input/required", "op": "count", "value": 2}, True),
    ({"pointer": "/spec/input/required", "op": "count", "value": 3}, False),
    ({"pointer": "/kind", "op": "count", "value": 3}, False),
    ({"pointer": "/spec/input/required/0", "op": "equals", "value": "n"}, True),
    ({"pointer": "/spec/input/required/7", "op": "exists"}, False),
    ({"pointer": "/spec/input/required/x", "op": "exists"}, False),
    ({"pointer": "/kind/x", "op": "exists"}, False),
]


@pytest.mark.parametrize(("assertion", "holds"), ASSERTIONS)
def test_assertions(tmp_path: Path, assertion: dict[str, Any], holds: bool) -> None:
    directory = task(tmp_path, {"assertions": [{"file": OUT, "because": "", **assertion}]})
    result = check(directory, manifest({}))
    assert result.checks["assertions"] is holds
    assert codes(result) == ([] if holds else ["PGB002"])


def test_behaviour_values_and_errors(tmp_path: Path) -> None:
    checks = behaviour(
        "/spec/steps/done/output/x",
        {"scope": {"input": {"n": 2, "name": "a"}}, "expect": 5},
        {"scope": {"input": {"n": 0, "name": "a"}}, "error": True},
    )
    directory = task(tmp_path, checks)
    assert check(directory, manifest({"x": "${ 10 / input.n }"})).solved
    wrong = check(directory, manifest({"x": "${ 10 - input.n * 2 }"}))
    assert codes(wrong) == ["PGB003", "PGB004"]
    raises = check(directory, manifest({"x": "${ 10 / (input.n - 2) }"}))
    assert codes(raises) == ["PGB004", "PGB004"]
    assert "ends in an error" in str(raises.diagnostics[0]["message"])


def test_behaviour_of_templates_in_every_language(tmp_path: Path) -> None:
    cases = [
        {"scope": {"input": {"n": 2, "name": "a"}}, "expect": "a has 2"},
        {"scope": {"input": {"n": 0, "name": "b"}}, "expect": "b has 0"},
    ]
    directory = task(tmp_path, behaviour("/spec/steps/done/output/x", *cases))
    text = manifest({"x": "${ input.name } has ${ input.n }"})
    for language in ("cel", "jsonata", "jmespath"):
        assert check(directory, text, language).solved, language


@pytest.mark.parametrize(
    ("expression", "expected"),
    [("${ input.n > 1 }", "x true"), ("${ input.n / 4 }", "x 0.5"), ("${ input.n * 1.0 }", "x 2")],
)
def test_jsonata_template_conversions(tmp_path: Path, expression: str, expected: str) -> None:
    case = {"scope": {"input": {"n": 2, "name": "a"}}, "expect": expected}
    directory = task(tmp_path, behaviour("/spec/steps/done/output/x", case))
    assert check(directory, manifest({"x": f"x {expression}"}), "jsonata").solved


def test_template_of_a_list_is_an_error_in_the_libraries(tmp_path: Path) -> None:
    case = {"scope": {"input": {"n": 2, "name": "a"}}, "error": True}
    directory = task(tmp_path, behaviour("/spec/steps/done/output/x", case))
    assert check(directory, manifest({"x": "x ${ [input.n] }"}), "jsonata").solved
    case = {"scope": {"input": {"n": 2, "name": "a"}}, "expect": "x"}
    directory = task(tmp_path, behaviour("/spec/steps/done/output/x", case))
    failed = check(directory, manifest({"x": "x ${ input.n.y.z }"}), "jmespath")
    assert codes(failed) == ["PGX202"]
    errors = check(directory, manifest({"x": "${ abs('a') }"}), "jmespath")
    assert codes(errors) == ["PGB004"]


def test_absent_member_is_followed_without_a_presence_test(tmp_path: Path) -> None:
    checks = behaviour(
        "/spec/steps/done/output/x",
        {"scope": {"input": {"n": 1, "name": "a", "note": "hi"}}, "expect": "hi"},
        {"scope": {"input": {"n": 1, "name": "a"}}, "expect": None},
    )
    directory = task(tmp_path, checks)
    result = check(directory, manifest({"x": "${ input.note }"}))
    assert codes(result) == ["PGB003"]
    assert "absent" in str(result.diagnostics[0]["message"])


def test_behaviour_that_cannot_be_run(tmp_path: Path) -> None:
    case = {"scope": {"input": {"n": 1, "name": "a"}}, "expect": 1}
    literal = task(tmp_path / "a", behaviour("/spec/steps/done/output/x", case))
    assert codes(check(literal, manifest({"x": 1}))) == ["PGB005"]
    missing = task(
        tmp_path / "b", behaviour("/spec/steps/done/output/x", {"scope": {}, "expect": 1})
    )
    assert codes(check(missing, manifest({"x": "${ input.n }"}))) == ["PGB005"]
    invalid = task(tmp_path / "c", behaviour("/spec/steps/done/output/x", case))
    assert codes(check(invalid, manifest({"x": "${ input.m }"}))) == ["PGX202"]


def test_behaviour_of_an_expression_whose_scope_is_not_derived(tmp_path: Path) -> None:
    trigger = dump(
        {
            "apiVersion": "processgrid/v1alpha1",
            "kind": "Trigger",
            "metadata": {"name": "t"},
            "spec": {
                "type": "event",
                "target": {"process": "p", "channel": "stable"},
                "topic": "lab.counts",
                "input": {"n": "${ trigger.count + 1 }"},
            },
        }
    )
    case = {"scope": {"trigger": {"count": 1}}, "expect": 2}
    plain = {"behaviour": [{"file": "t.yaml", "pointer": "/spec/input/n", "cases": [case]}]}
    directory = task(tmp_path / "a", plain, outputs=["t.yaml"])
    result = check_solution(directory, "cel", {"t.yaml": trigger})
    assert "PGB005" in codes(result)
    types = {
        "trigger": {
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "required": ["count"],
            "additionalProperties": False,
        }
    }
    typed = {"behaviour": [{**plain["behaviour"][0], "types": types}]}
    directory = task(tmp_path / "b", typed, outputs=["t.yaml"])
    result = check_solution(directory, "cel", {"t.yaml": trigger})
    assert "PGB005" not in codes(result)
    assert result.checks["behaviour"] is True


def test_result_as_json(tmp_path: Path) -> None:
    directory = task(tmp_path, {})
    data = check(directory, manifest({})).to_json()
    assert data == {
        "solved": True,
        "undecided": False,
        "checks": {"validity": True, "assertions": True, "behaviour": True},
        "diagnostics": [],
    }


CHANGE = TASKS / "change" / "flag-acidic-vial"
CHANGED = "processes/check-vial.yaml"


def solution_files(directory: Path, language: str = "cel") -> dict[str, str]:
    root = directory / "solutions" / language
    return {
        str(p.relative_to(root)): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_an_empty_answer_to_a_change_task_is_a_missing_output_not_the_start_file() -> None:
    result = check_solution(CHANGE, "cel", {})
    assert_diagnostics(list(result.diagnostics))
    assert not result.solved
    assert [(d["code"], d["source"]) for d in result.diagnostics] == [("PGB001", CHANGED)]


def test_a_returned_output_of_a_change_task_is_checked() -> None:
    result = check_solution(CHANGE, "cel", solution_files(CHANGE))
    assert result.solved, result.diagnostics


def test_a_file_that_is_not_an_output_does_not_replace_a_start_file() -> None:
    files = solution_files(CHANGE)
    measure = (CHANGE / "start" / "skills" / "measure-ph.yaml").read_text(encoding="utf-8")
    # A replacement that would break the process if it were taken: the output loses `ph`.
    files["skills/measure-ph.yaml"] = measure.replace("ph:", "pH:")
    files["skills/extra.yaml"] = "kind: [\n"
    result = check_solution(CHANGE, "cel", files)
    assert result.solved, result.diagnostics
    assert result.diagnostics == ()
