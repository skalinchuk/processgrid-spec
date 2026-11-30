"""The paired controls of every task: the Python column of the eligibility table.

The column is computed from the expression jobs (`authoring_checker.jobs`) alone, so that the
checker of every ecosystem judges the same expressions in the same scopes. A language passes
the pair of a task when no job of the reference solution has a diagnostic, and, before
anything is evaluated, a job of the wrong solution `wrong/misspelt-field/<language>/` has a
diagnostic that names the misspelt field in its `actual` or its message and, when it has a
span, covers the field with it.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import cast

from authoring_checker import __version__
from authoring_checker.jobs import CONTROL, Job, judge, names_field, task_directories
from authoring_checker.jsondata import Json
from authoring_checker.languages import IMPLEMENTATIONS, LANGUAGES
from authoring_checker.task import load_task


def pair(jobs: Sequence[Job], language: str) -> dict[str, Json]:
    """Judge the paired control of one task in one language from its jobs."""
    reference = [j for j in jobs if j["solution"] == "reference"]
    wrong = [j for j in jobs if j["solution"] == CONTROL]
    problems: list[str] = []
    reference_diagnostics = [d for job in reference for d in judge(job)]
    if not reference:
        problems.append("the reference solution holds no expression")
    if reference_diagnostics:
        problems.append("a job of the reference solution has a diagnostic")
    fields = {str(j["expectMisspelt"]) for j in wrong if isinstance(j["expectMisspelt"], str)}
    field = next(iter(fields)) if len(fields) == 1 else None
    wrong_diagnostics: list[Json] = []
    named = False
    for job in wrong:
        for diagnostic in judge(job):
            wrong_diagnostics.append(diagnostic)
            named = named or (isinstance(field, str) and names_field(diagnostic, job, field))
    if not isinstance(field, str):
        problems.append(f"the task has no control wrong/{CONTROL}/{language} with a field")
    elif not named:
        problems.append(f"no diagnostic names the misspelt field '{field}'")
    out: dict[str, Json] = {
        "pass": not problems,
        "reference": {"jobs": len(reference), "diagnostics": cast("Json", reference_diagnostics)},
        "wrong": {
            "jobs": len(wrong),
            "field": field,
            "named": named,
            "diagnostics": wrong_diagnostics,
        },
    }
    if problems:
        out["problems"] = cast("Json", problems)
    return out


def eligibility(
    jobs: Sequence[Job], tasks: Sequence[tuple[str, frozenset[str]]]
) -> dict[str, Json]:
    """The table: for every task with expressions and its inexpressible languages, each cell."""
    rows: list[Json] = []
    summary = {language: {"pairs": 0, "passed": 0} for language in LANGUAGES}
    for task, inexpressible in tasks:
        cells: dict[str, Json] = {}
        for language in LANGUAGES:
            if language in inexpressible:
                cells[language] = {"pass": None, "inexpressible": True}
                continue
            mine = [j for j in jobs if j["task"] == task and j["language"] == language]
            cell = pair(mine, language)
            cells[language] = cell
            summary[language]["pairs"] += 1
            summary[language]["passed"] += 1 if cell["pass"] else 0
        rows.append({"task": task, "languages": cells})
    return {
        "formatVersion": 1,
        "ecosystem": "python",
        "checker": {"name": "authoring-checker", "version": __version__},
        "implementations": cast("Json", dict(IMPLEMENTATIONS)),
        "summary": {
            language: {
                **counts,
                "allPassed": counts["pairs"] > 0 and counts["passed"] == counts["pairs"],
            }
            for language, counts in summary.items()
        },
        "tasks": rows,
    }


def tasks_with_expressions(tasks: Path) -> list[tuple[str, frozenset[str]]]:
    """The identifier and the inexpressible languages of every task with expressions."""
    out: list[tuple[str, frozenset[str]]] = []
    for directory in task_directories(tasks):
        task = load_task(directory)
        if task.expressions:
            out.append((task.id, task.inexpressible))
    return out
