"""Expression jobs: every embedded expression of the paired controls, with its scope.

The scope of each expression is derived once, here, and written out
(`expression-jobs.schema.json`), so that the checkers of every ecosystem judge the same
expressions in the same scopes and none has to derive scopes again. `judge` is how the Python
checker judges a job; the eligibility table of this checker is computed from the jobs alone.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import cast

from authoring_checker.check import check_files, given_scopes
from authoring_checker.expressions.common.embedding import Embedded
from authoring_checker.jsondata import Json
from authoring_checker.languages import LANGUAGES, language, split_string
from authoring_checker.report import JsonDiagnostic, from_expression
from authoring_checker.static import mentions
from authoring_checker.task import Task, load_task

CONTROL = "misspelt-field"
SOLUTIONS = ("reference", CONTROL)

type Job = dict[str, Json]


def task_directories(tasks: Path) -> Iterator[Path]:
    """Every task directory below `tasks`: a directory that holds a `task.yaml`."""
    for path in sorted(tasks.rglob("task.yaml")):
        yield path.parent


def has_expression(task: Task, language_name: str) -> bool:
    """Whether an output file of the reference solution of a language holds a `${`."""
    reference = task.solution(language_name)
    return any("${" in reference.get(path, "") for path in task.outputs)


def solution_files(task: Task, language_name: str, solution: str) -> dict[str, str]:
    """The files of one member of the paired control."""
    if solution == "reference":
        return task.solution(language_name)
    return task.wrong(CONTROL, language_name)


def task_jobs(task: Task, language_name: str, solution: str, spec_root: Path) -> list[Job]:
    """The jobs of one member of the paired control of a task in a language."""
    files = solution_files(task, language_name, solution)
    if not files:
        return []
    expectation = task.wrong_expectation(CONTROL).get("field") if solution == CONTROL else None
    validity = check_files(
        {**task.start_files(), **files}, language_name, spec_root, given_scopes(task)
    )
    jobs: list[Job] = []
    for (source, pointer), site in sorted(validity.static.sites.items()):
        if source not in task.outputs:
            continue
        parts, whole, _error = split_string(site.value)
        derived = site.scope is not None and not mentions(site.value, site.untyped)
        for part in parts:
            if not isinstance(part, Embedded):
                continue
            jobs.append(
                {
                    "task": task.id,
                    "language": language_name,
                    "solution": solution,
                    "file": source,
                    "pointer": pointer,
                    "form": "whole" if whole else "template",
                    "value": site.value,
                    "text": part.expression,
                    "offset": part.offset,
                    "absentAllowed": site.member and whole,
                    "scope": cast("Json", site.scope) if derived else None,
                    "expectMisspelt": expectation if isinstance(expectation, str) else None,
                }
            )
    return jobs


def directories_of(tasks: Path | Sequence[Path]) -> list[Path]:
    """The task directories below a directory, or the task directories given, such as those of a
    revision of the task set (`authoring_checker.revisions.task_directories`)."""
    return list(task_directories(tasks)) if isinstance(tasks, Path) else list(tasks)


def all_jobs(tasks: Path | Sequence[Path], spec_root: Path) -> list[Job]:
    """The jobs of every task, every language and both members of the pair: of the tasks below a
    directory, or of the task directories given.

    A task contributes jobs in every language it does not declare inexpressible whose reference
    solution holds an expression, whether or not the task is marked as turning on expressions.
    """
    jobs: list[Job] = []
    for directory in directories_of(tasks):
        task = load_task(directory)
        for language_name in LANGUAGES:
            if language_name in task.inexpressible or not has_expression(task, language_name):
                continue
            for solution in SOLUTIONS:
                jobs.extend(task_jobs(task, language_name, solution, spec_root))
    return jobs


def judge(job: Mapping[str, Json]) -> list[JsonDiagnostic]:
    """The diagnostics of a job, without evaluating anything.

    The expression is checked as a whole value in its scope, or only parsed when the job has
    no scope; its spans are given in the manifest string.
    """
    checker = language(str(job["language"]))
    text = f"${{{job['text']}}}"
    shift = int(str(job["offset"])) - 2
    scope = job["scope"]
    if isinstance(scope, dict):
        checked = checker.check(text, scope)
        found = checked.diagnostics
        if job["absentAllowed"] is True and checked.plain_path:
            found = [d for d in found if d.code != "PGX205"]
    else:
        found = checker.parse_only(text)
    return [
        from_expression(d.shifted(shift, None), str(job["file"]), str(job["pointer"]))
        for d in found
    ]


def names_field(diagnostic: Mapping[str, Json], job: Mapping[str, Json], field: str) -> bool:
    """Whether a diagnostic of a job names the misspelt field, at the field when it has a span."""
    named = diagnostic.get("actual") == field or f"'{field}'" in str(diagnostic.get("message"))
    if not named:
        return False
    span = diagnostic.get("span")
    if not isinstance(span, dict):
        return True
    shift = int(str(job["offset"]))
    text = str(job["text"])
    start = int(str(span["start"])) - shift
    end = int(str(span["end"])) - shift
    return field in text[max(start, 0) : max(end, 0)]
