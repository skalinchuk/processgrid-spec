"""The task set of the benchmark, checked by this checker: what it scores is what the tasks mean.

Every reference solution and every accepted alternative solves its task; every wrong solution
fails the check its `expect.yaml` names and, when it names a `code`, is reported with that code
(at its `pointer`, when given). The independent check of the task set in `tests/` of the benchmark
uses the expression spike and cannot decide the assertions of meaning or the static rules beyond
expressions; this test does.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from authoring_checker import check_solution
from authoring_checker.revisions import revisions, task_directories
from authoring_checker.task import load_task, read_tree

from .conftest import LANGUAGES, SPEC_ROOT

BENCH = SPEC_ROOT / "benchmarks" / "authoring"
DIRECTORIES = sorted({d for r in revisions(BENCH) for d in task_directories(BENCH, r)})
"""Every task directory of every revision of the task set, each once."""


def _languages(directory: Path) -> list[str]:
    task = load_task(directory)
    return [language for language in LANGUAGES if language not in task.inexpressible]


def _members(kind: str) -> list[tuple[Path, str, str]]:
    return [
        (directory, member.name, language)
        for directory in DIRECTORIES
        if (directory / kind).is_dir()
        for member in sorted(p for p in (directory / kind).iterdir() if p.is_dir())
        for language in _languages(directory)
        if (member / language).is_dir()
    ]


def _id(value: object) -> str:
    if not isinstance(value, Path):
        return str(value)
    revision = value.parents[1].name
    return f"{revision}/{value.name}" if revision.isdigit() else value.name


def test_the_task_set_is_there() -> None:
    assert len(DIRECTORIES) >= 30


@pytest.mark.parametrize(
    ("directory", "language"),
    [(d, language) for d in DIRECTORIES for language in _languages(d)],
    ids=_id,
)
def test_the_reference_solution_solves_its_task(directory: Path, language: str) -> None:
    task = load_task(directory)
    result = check_solution(directory, language, task.solution(language), spec_root=SPEC_ROOT)
    assert result.solved, result.diagnostics


@pytest.mark.parametrize(("directory", "name", "language"), _members("alternatives"), ids=_id)
def test_an_alternative_solves_its_task(directory: Path, name: str, language: str) -> None:
    task = load_task(directory)
    files = {**task.solution(language), **read_tree(directory / "alternatives" / name / language)}
    result = check_solution(directory, language, files, spec_root=SPEC_ROOT)
    assert result.solved, result.diagnostics


@pytest.mark.parametrize(("directory", "name", "language"), _members("wrong"), ids=_id)
def test_a_wrong_solution_fails_its_check(directory: Path, name: str, language: str) -> None:
    task = load_task(directory)
    expectation = task.wrong_expectation(name)
    files = {**task.solution(language), **task.wrong(name, language)}
    result = check_solution(directory, language, files, spec_root=SPEC_ROOT)
    assert not result.solved
    assert result.checks[str(expectation["check"])] is False, result.diagnostics
    code = expectation.get("code")
    if isinstance(code, str):
        pointer = expectation.get("pointer")
        assert any(
            d["code"] == code and (pointer is None or d["pointer"] == pointer)
            for d in result.diagnostics
        ), result.diagnostics
