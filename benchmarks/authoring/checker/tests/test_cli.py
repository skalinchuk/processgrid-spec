"""The command line: checking a solution, the expression jobs, eligibility and conformance."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from authoring_checker.cli import main
from authoring_checker.spec import ROOT_VARIABLE

from .conftest import TASKS, TESTS

CHANGE = TASKS / "change" / "flag-acidic-vial"
JOBS_SCHEMA: Any = json.loads((TESTS.parent / "expression-jobs.schema.json").read_text("utf-8"))


def test_check_reference_solution(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(CHANGE), "--language", "cel"]) == 0
    assert json.loads(capsys.readouterr().out)["solved"] is True


def test_check_wrong_solution(capsys: pytest.CaptureFixture[str]) -> None:
    solution = CHANGE / "wrong" / "boundary" / "jmespath"
    assert main([str(CHANGE), "--language", "jmespath", "--solution", str(solution)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["checks"]["behaviour"] is False


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        [str(TASKS), "--language", "cel"],
        [str(CHANGE), "--language", "python"],
        [str(CHANGE), "--language", "cel", "--solution", str(CHANGE / "nothing")],
        ["eligibility", "--tasks", str(TASKS / "nothing"), "--out", "x.json"],
    ],
)
def test_usage_errors(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(arguments)
    assert raised.value.code == 2


def test_task_error_is_a_usage_error(tmp_path: Path) -> None:
    (tmp_path / "task.yaml").write_text("id: x\nfamily: other\noutputs: []\n", encoding="utf-8")
    assert main([str(tmp_path), "--language", "cel", "--solution", str(tmp_path)]) == 2


def test_spec_root_from_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ROOT_VARIABLE, str(tmp_path))
    assert main([str(CHANGE), "--language", "cel"]) == 2


def test_expressions_and_eligibility(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs.json"
    assert main(["expressions", "--tasks", str(TASKS), "--out", str(jobs)]) == 0
    document = json.loads(jobs.read_text(encoding="utf-8"))
    jsonschema.validate(document, JOBS_SCHEMA)
    assert len(document["jobs"]) == 60
    table = tmp_path / "table.json"
    arguments = ["eligibility", "--tasks", str(TASKS), "--out", str(table)]
    assert main([*arguments, "--jobs", str(jobs)]) == 0
    derived = tmp_path / "derived.json"
    assert main(["eligibility", "--tasks", str(TASKS), "--out", str(derived)]) == 0
    assert table.read_text(encoding="utf-8") == derived.read_text(encoding="utf-8")
    summary = json.loads(table.read_text(encoding="utf-8"))["summary"]
    assert summary["cel"] == {
        "cells": 3,
        "pairs": 3,
        "passed": 3,
        "inexpressible": 0,
        "noExpression": 0,
        "missing": 0,
        "allPassed": True,
    }


def test_eligibility_fails_without_a_named_field(tmp_path: Path) -> None:
    tasks = tmp_path / "tasks"
    shutil.copytree(CHANGE, tasks / "flag-acidic-vial")
    wrong = tasks / "flag-acidic-vial" / "wrong" / "misspelt-field" / "jsonata"
    # The control now misspells a field the names-only check cannot follow.
    path = wrong / "processes" / "check-vial.yaml"
    text = path.read_text(encoding="utf-8").replace(
        "steps.measure.output.hp", "$lookup(steps.measure.output, 'hp')"
    )
    path.write_text(text, encoding="utf-8")
    shutil.rmtree(tasks / "flag-acidic-vial" / "wrong" / "misspelt-field" / "cel")
    data = (tasks / "flag-acidic-vial" / "task.yaml").read_text(encoding="utf-8")
    (tasks / "flag-acidic-vial" / "task.yaml").write_text(
        data + "inexpressible:\n  - jmespath\n", encoding="utf-8"
    )
    table = tmp_path / "table.json"
    assert main(["eligibility", "--tasks", str(tasks), "--out", str(table)]) == 1
    cells = json.loads(table.read_text(encoding="utf-8"))["tasks"][0]["languages"]
    assert cells["cel"]["pass"] is False
    assert cells["jsonata"]["pass"] is False
    assert cells["jmespath"] == {"category": "inexpressible", "pass": None, "inexpressible": True}


def test_every_task_is_a_cell_and_a_missing_control_fails(tmp_path: Path) -> None:
    tasks = tmp_path / "tasks"
    shutil.copytree(CHANGE, tasks / "change" / "flag-acidic-vial")
    shutil.rmtree(tasks / "change" / "flag-acidic-vial" / "wrong" / "misspelt-field" / "jsonata")
    # A task whose reference holds no expression: not applicable in every language.
    plain = tasks / "repair" / "plain"
    for language in ("cel", "jsonata", "jmespath"):
        (plain / "solutions" / language).mkdir(parents=True)
        (plain / "solutions" / language / "a.yaml").write_text("kind: Policy\n", encoding="utf-8")
    (plain / "task.yaml").write_text(
        "id: plain\nfamily: repair\noutputs: [a.yaml]\n", encoding="utf-8"
    )
    table = tmp_path / "table.json"
    assert main(["eligibility", "--tasks", str(tasks), "--out", str(table)]) == 1
    document = json.loads(table.read_text(encoding="utf-8"))
    rows = {row["task"]: row["languages"] for row in document["tasks"]}
    assert rows["flag-acidic-vial"]["jsonata"]["category"] == "missing"
    assert rows["flag-acidic-vial"]["jsonata"]["pass"] is False
    assert rows["flag-acidic-vial"]["cel"]["category"] == "pair"
    assert rows["plain"]["cel"] == {"category": "no-expression", "pass": None}
    assert document["summary"]["jsonata"]["missing"] == 1
    assert document["summary"]["jsonata"]["noExpression"] == 1
    assert document["summary"]["jsonata"]["allPassed"] is False
    assert document["summary"]["cel"]["allPassed"] is True


def test_conformance_writes_and_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["conformance", "--check"]) == 0
    assert main(["conformance", "--out-dir", str(tmp_path)]) == 0
    written = tmp_path / "conformance" / "results" / "reference-checker.json"
    assert json.loads(written.read_text(encoding="utf-8"))["totals"]["fail"] == 0
    assert main(["conformance", "--check", "--out-dir", str(tmp_path / "empty")]) == 1
    assert "differs" in capsys.readouterr().out
