"""The fixture tasks: a create, a change and a repair task, in every language."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from authoring_checker import check_solution
from authoring_checker.eligibility import pair
from authoring_checker.jobs import CONTROL, task_directories, task_jobs
from authoring_checker.task import load_task

from .conftest import LANGUAGES, SPEC_ROOT, TASKS, assert_diagnostics

DIRECTORIES = list(task_directories(TASKS))


def test_every_family_has_a_fixture() -> None:
    assert sorted(load_task(d).family for d in DIRECTORIES) == ["change", "create", "repair"]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("directory", DIRECTORIES, ids=lambda d: d.name)
def test_reference_solution_solves_the_task(directory: Path, language: str) -> None:
    task = load_task(directory)
    result = check_solution(directory, language, task.solution(language))
    assert result.diagnostics == ()
    assert result.solved
    assert dict(result.checks) == {"validity": True, "assertions": True, "behaviour": True}


def _wrong(directory: Path) -> list[tuple[Path, str]]:
    return [(directory, p.name) for p in sorted((directory / "wrong").iterdir()) if p.is_dir()]


WRONG = [item for directory in DIRECTORIES for item in _wrong(directory)]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize(("directory", "name"), WRONG, ids=lambda x: getattr(x, "name", x))
def test_wrong_solution_fails_the_named_check(directory: Path, name: str, language: str) -> None:
    task = load_task(directory)
    expectation = task.wrong_expectation(name)
    result = check_solution(directory, language, task.wrong(name, language))
    assert not result.solved
    assert result.checks[str(expectation["check"])] is False
    assert result.diagnostics
    assert_diagnostics(list(result.diagnostics))
    for item in result.diagnostics:
        assert item["source"] in task.outputs


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("directory", DIRECTORIES, ids=lambda d: d.name)
def test_paired_control_passes(directory: Path, language: str) -> None:
    task = load_task(directory)
    jobs = [
        job
        for solution in ("reference", CONTROL)
        for job in task_jobs(task, language, solution, SPEC_ROOT)
    ]
    cell = pair(jobs, language)
    assert cell["pass"] is True, cell
    wrong: Any = cell["wrong"]
    assert wrong["named"] is True
    field = task.wrong_expectation(CONTROL)["field"]
    named = [d for d in wrong["diagnostics"] if d.get("actual") == field]
    assert named
    assert_diagnostics(named)
    for item in named:
        assert "span" in item
