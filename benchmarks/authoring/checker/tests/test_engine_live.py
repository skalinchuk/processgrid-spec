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
from authoring_checker.revisions import latest, revisions, task_directories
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

BENCH = SPEC_ROOT / "benchmarks" / "authoring"

UNSOLVED = "it does not solve the task"
LIKE_THE_REFERENCE = (
    "the check behaviour fails the reference solution too, with the same diagnostics"
)
DATASET = frozenset({("PGV110", "evals/peak-identification.yaml", "/spec/dataset")})
URGENT = frozenset(
    {
        ("PGB005", "triggers/partner-submissions.yaml", "/spec/filter"),
        ("PGB005", "triggers/partner-submissions.yaml", "/spec/input/priority"),
        ("PGV021", "triggers/partner-submissions.yaml", "/spec/input"),
    }
)
ALARM = frozenset({("PGB005", "triggers/instrument-alarms.yaml", "/spec/filter")})

type Member = tuple[str, str, str]
type Reason = tuple[str, frozenset[tuple[str, str, str]]]

KNOWN: dict[int, dict[Member, Reason]] = {}
"""Where the engine disagrees with each revision of the task set, and why: the reason the task set
gives and the code, file and pointer of every diagnostic. Each is a defect of the task; a member
that disagrees for another reason is a change, and fails the test. A revision not listed here has
no disagreement."""

KNOWN[1] = {
    # The suite's dataset gives expected outputs without the required `explanation` of the
    # agent's output type (PGV110), in the start files of four tasks.
    ("change-add-drift-gate", "solution", "reference"): (UNSOLVED, DATASET),
    ("create-peak-evaluation-suite", "solution", "reference"): (UNSOLVED, DATASET),
    ("create-release-policy", "solution", "reference"): (UNSOLVED, DATASET),
    ("create-release-policy", "alternative", "unreleased-by-default"): (UNSOLVED, DATASET),
    ("repair-policy-gates", "solution", "reference"): (UNSOLVED, DATASET),
    # The environment names a process or a connection its package does not hold (PGV015).
    ("change-promote-canary", "solution", "reference"): (
        UNSOLVED,
        frozenset(
            {
                ("PGV015", "environments/prod.yaml", "/spec/channels/processes/report-results"),
                ("PGV015", "environments/prod.yaml", "/spec/connections/lab-model/connection"),
            }
        ),
    ),
    ("repair-environment-effects", "solution", "reference"): (
        UNSOLVED,
        frozenset(
            {("PGV015", "environments/lab-dev.yaml", "/spec/channels/processes/sample-intake")}
        ),
    ),
    # The behaviour cases of event triggers give no `publishedAt`, which the context of an
    # event always has (PGB005); in one of them the input's conditional is a `string`, not
    # the enumeration the process's input requires (PGV021).
    ("change-add-urgent-request-filter", "solution", "reference"): (UNSOLVED, URGENT),
    ("change-add-urgent-request-filter", "wrong", "stat-forgotten"): (LIKE_THE_REFERENCE, URGENT),
    ("create-instrument-alarm-trigger", "solution", "reference"): (UNSOLVED, ALARM),
    ("create-instrument-alarm-trigger", "wrong", "acknowledgement-ignored"): (
        LIKE_THE_REFERENCE,
        ALARM,
    ),
    ("create-instrument-alarm-trigger", "wrong", "code-contains-prefix"): (
        LIKE_THE_REFERENCE,
        ALARM,
    ),
}
"""Revision 1, the task set of the runs of 2026-11-30 and 2026-12-01. Revision 2 repairs every
one of these tasks."""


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


@pytest.mark.parametrize("revision", revisions(BENCH))
def test_the_engine_disagrees_with_the_task_set_only_where_a_task_is_wrong(revision: int) -> None:
    known = KNOWN.get(revision, {})
    directories = task_directories(BENCH, revision)
    table = judge_task_set(directories, "cel", checker_of(PROCESSGRID, SPEC_ROOT))
    found: dict[Member, Reason] = {
        (str(row["task"]), str(member["kind"]), str(member["name"])): (
            str(member["problem"]),
            frozenset(
                (str(d["code"]), str(d["source"]), str(d["pointer"]))
                for d in cast("list[dict[str, Json]]", member["diagnostics"])
            ),
        )
        for row in cast("list[dict[str, Json]]", table["tasks"])
        for member in cast("list[dict[str, Json]]", row["members"])
        if member.get("problem") is not None
    }
    assert found == known
    summary = cast("dict[str, Any]", table["summary"])
    assert summary["undecided"] == 0
    assert summary["disagreements"] == len(known)
    assert summary["pairs"]["judged"] == summary["pairs"]["agree"] > 0


def test_the_latest_revision_of_the_task_set_has_no_known_disagreement() -> None:
    assert not KNOWN.get(latest(BENCH))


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
