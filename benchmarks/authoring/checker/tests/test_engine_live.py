"""The `processgrid` backend with the engine itself.

These tests need the engine's wheel in the backend project (benchmarks/authoring/README.md, The
processgrid backend). On a machine without it, or without uv, they are skipped, with the reason,
and pytest counts them as skipped. A broken pin is no reason to skip: a wheel whose SHA-256 is not
the one the lock pins, or a pin that cannot be read, makes them fail with the cause.
"""

from __future__ import annotations

import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from authoring_checker.backends import PROCESSGRID
from authoring_checker.cli import main
from authoring_checker.engine import (
    BackendError,
    EngineChecker,
    engine_for,
    project_of,
    read_pin,
    unavailable,
)
from authoring_checker.jsondata import Json
from authoring_checker.task import load_task
from authoring_checker.taskset import checker_of, judge_task_set

from .conftest import PROBE, SLOW_PATTERN, SLOW_VALUE, SPEC_ROOT, TASKS, probe_task


def _reason() -> str | None:
    """Why these tests are skipped here: only a missing wheel or a missing uv."""
    try:
        return unavailable(project_of(SPEC_ROOT))
    except BackendError:
        return None  # a broken pin: the tests run, and fail on it


REASON = _reason()
pytestmark = pytest.mark.skipif(
    REASON is not None, reason=f"the processgrid backend is not available here: {REASON}"
)

TASK_SET = SPEC_ROOT / "benchmarks" / "authoring" / "tasks"

KNOWN: frozenset[tuple[str, str, str]] = frozenset(
    {
        # The suite's dataset gives expected outputs without the required `explanation` of the
        # agent's output type (PGV110), in the start files of four tasks.
        ("change-add-drift-gate", "solution", "reference"),
        ("create-peak-evaluation-suite", "solution", "reference"),
        ("create-release-policy", "solution", "reference"),
        ("create-release-policy", "alternative", "unreleased-by-default"),
        ("repair-policy-gates", "solution", "reference"),
        # The environment names a process or a connection its package does not hold (PGV015).
        ("change-promote-canary", "solution", "reference"),
        ("repair-environment-effects", "solution", "reference"),
        # The behaviour cases of event triggers give no `publishedAt`, which the context of an
        # event always has (PGB005); in one of them the input's conditional is a `string`, not
        # the enumeration the process's input requires (PGV021).
        ("change-add-urgent-request-filter", "solution", "reference"),
        ("change-add-urgent-request-filter", "wrong", "stat-forgotten"),
        ("create-instrument-alarm-trigger", "solution", "reference"),
        ("create-instrument-alarm-trigger", "wrong", "acknowledgement-ignored"),
        ("create-instrument-alarm-trigger", "wrong", "code-contains-prefix"),
    }
)
"""Where the engine disagrees with the task set, and why; each is a defect of the task."""


def test_the_engine_is_the_pinned_version() -> None:
    engine = engine_for(SPEC_ROOT)
    engine.call("scopes", {"manifests": {"a.yaml": {}}})
    assert engine.version == read_pin(project_of(SPEC_ROOT)).version


def test_the_engine_reads_numbers_exactly() -> None:
    given: Json = {
        "language": "cel",
        "expression": "x == 0.1",
        "variables": {"x": {"type": {"type": "number"}, "value": 0.1}},
    }
    result = engine_for(SPEC_ROOT).call("evaluate", given)
    assert result == {"outcome": "value", "value": True, "type": {"type": "boolean"}}


def test_the_test_tasks_agree_with_the_engine() -> None:
    table = judge_task_set(TASKS, "cel", checker_of(PROCESSGRID, SPEC_ROOT))
    summary = cast("dict[str, Json]", table["summary"])
    assert summary["disagreements"] == 0
    assert summary["eligible"] is True


def test_the_engine_disagrees_with_the_task_set_only_where_a_task_is_wrong() -> None:
    table = judge_task_set(TASK_SET, "cel", checker_of(PROCESSGRID, SPEC_ROOT))
    found = {
        (str(row["task"]), str(member["kind"]), str(member["name"]))
        for row in cast("list[dict[str, Json]]", table["tasks"])
        for member in cast("list[dict[str, Json]]", row["members"])
        if member.get("problem") is not None
    }
    assert found == KNOWN
    summary = cast("dict[str, dict[str, int]]", table["summary"])
    assert summary["pairs"]["judged"] == summary["pairs"]["agree"] > 0


def test_a_submitted_pattern_is_matched_in_the_engine_within_the_deadline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A backtracking matcher takes exponential time on SLOW_VALUE; the engine's does not.
    input_type: dict[str, Json] = {
        "type": "object",
        "properties": {"code": {"type": "string", "pattern": SLOW_PATTERN}},
        "required": ["code"],
        "additionalProperties": False,
    }
    task, solution = probe_task(tmp_path / "probe", input_type, {"input": {"code": SLOW_VALUE}})
    engine = engine_for(SPEC_ROOT)
    engine.call("scopes", {"manifests": {"a.yaml": {}}})  # started: its start is not timed
    capsys.readouterr()
    began = time.monotonic()
    status = main(
        [str(task), "--language", "cel", "--solution", str(solution), "--backend", "processgrid"]
    )
    elapsed = time.monotonic() - began
    assert elapsed < engine.timeout
    assert status == 1
    result = json.loads(capsys.readouterr().out)
    assert result["checks"] == {"validity": True, "assertions": True, "behaviour": False}
    assert [(d["code"], d["pointer"]) for d in result["diagnostics"]] == [
        ("PGB005", "/spec/steps/done/output/ok")
    ]
    assert "PGS014" in result["diagnostics"][0]["message"]


def test_a_bound_the_engine_derives_stays_exact_to_its_membership(tmp_path: Path) -> None:
    # A binary float rounds the bound to 1, which 1 would fit.
    input_type: dict[str, Json] = {
        "type": "object",
        "properties": {"n": {"type": "number", "minimum": "MINIMUM"}},
        "required": ["n"],
        "additionalProperties": False,
    }
    _, solution = probe_task(
        tmp_path / "probe",
        input_type,
        {"input": {"n": 1}},
        expression="${ input.n > 0 }",
        literals={"MINIMUM": "1.0000000000000001"},
    )
    text = (solution / PROBE).read_text(encoding="utf-8")
    places = engine_for(SPEC_ROOT).call("scopes", {"manifests": {}, "files": {PROBE: text}})
    assert isinstance(places, list)
    found = cast("dict[str, Any]", places[0])["variables"]["input"]
    bound = found["properties"]["n"]["minimum"]
    assert isinstance(bound, Decimal)
    assert str(bound) == "1.0000000000000001"
    checker = EngineChecker(load_task(TASKS / "change" / "flag-acidic-vial"), "cel", SPEC_ROOT)
    problem = checker.member({"n": 1}, found)
    assert problem is not None
    assert problem.pointer == "/n"
    assert "1.0000000000000001" in problem.reason
    exact: Any = {"n": Decimal("1.0000000000000001")}
    assert checker.member(exact, found) is None
