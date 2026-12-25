"""The committed eligibility evidence covers every revision of the task set, and the Python and
TypeScript columns of each revision agree.

Revision 1 is kept as it was measured, under `results/eligibility/`; revision `n`, from 2 on, is
under `results/eligibility/revision-<n>/` and names its revision. Whether each file is what the
checkers produce now is checked by `scripts/verify.sh benchmarks`; this test checks what the
files say against the task set and against each other, and needs no checker.

Run from the root of the repository with `uv run --project tools pytest benchmarks/authoring/tests`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

BENCH = Path(__file__).resolve().parents[1]
ELIGIBILITY = BENCH / "results" / "eligibility"
FILES = ("expression-jobs", "python", "typescript")
LANGUAGES = ("cel", "jsonata", "jmespath")
COUNTS = ("cells", "passed", "pairs", "inexpressible", "noExpression", "missing", "allPassed")


def revisions() -> list[int]:
    """Every revision of the task set, from the directories under `revisions/`; the resolvers'
    rules on their layout are tested with the checkers and the runner."""
    found = sorted(int(p.name) for p in (BENCH / "revisions").iterdir() if p.is_dir())
    return [1, *found]


def task_ids(revision: int) -> list[str]:
    """The identifiers of the tasks of a revision, in the order of family and identifier."""
    tasks: dict[str, str] = {p.name: p.parent.name for p in (BENCH / "tasks").glob("*/*") if p.is_dir()}
    for number in range(2, revision + 1):
        for p in (BENCH / "revisions" / str(number)).glob("*/*"):
            tasks[p.name] = p.parent.name
    return [task for task, _ in sorted(tasks.items(), key=lambda item: (item[1], item[0]))]


def tables(revision: int) -> Path:
    return ELIGIBILITY if revision == 1 else ELIGIBILITY / f"revision-{revision}"


def read(revision: int, name: str) -> dict[str, Any]:
    path = tables(revision) / f"{name}.json"
    assert path.is_file(), f"revision {revision} has no {path.relative_to(BENCH)}"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


REVISIONS = revisions()


def test_every_revision_is_counted() -> None:
    print(f"eligibility evidence of revisions {REVISIONS}")  # noqa: T201 - what was counted
    assert REVISIONS[0] == 1
    assert len(REVISIONS) >= 2, "the task set has revision 2; its tables are needed"
    directories = sorted(p.name for p in ELIGIBILITY.iterdir() if p.is_dir())
    assert directories == [f"revision-{n}" for n in REVISIONS[1:]], "a table of no revision"
    assert all(re.fullmatch(r"revision-[2-9][0-9]*", name) for name in directories)


@pytest.mark.parametrize("revision", REVISIONS)
def test_the_tables_of_a_revision_name_it_and_have_a_cell_for_every_task(revision: int) -> None:
    ids = task_ids(revision)
    assert ids
    jobs = read(revision, "expression-jobs")
    assert jobs["jobs"], f"revision {revision} has no expression job"
    assert {job["task"] for job in jobs["jobs"]} <= set(ids)
    for name in FILES:
        document = read(revision, name)
        # Revision 1 is kept as it was measured, before the tables named a revision.
        assert document.get("revision") == (None if revision == 1 else revision), name
    for ecosystem in ("python", "typescript"):
        table = read(revision, ecosystem)
        assert [row["task"] for row in table["tasks"]] == ids, ecosystem
        for language in LANGUAGES:
            assert table["summary"][language]["cells"] == len(ids)
    print(f"revision {revision}: {len(ids)} tasks, {len(jobs['jobs'])} jobs")  # noqa: T201


def differences(python: dict[str, Any], typescript: dict[str, Any]) -> tuple[int, list[str]]:
    """The cells compared, and every cell and count on which the two columns differ."""
    found: list[str] = []
    compared = 0
    if [r["task"] for r in python["tasks"]] != [r["task"] for r in typescript["tasks"]]:
        return 0, ["the columns have other tasks"]
    for left, right in zip(python["tasks"], typescript["tasks"], strict=True):
        for language in LANGUAGES:
            mine, theirs = left["languages"][language], right["languages"][language]
            compared += 1
            for key in ("category", "pass"):
                if mine[key] != theirs[key]:
                    found.append(f"{left['task']} {language} {key}: {mine[key]} / {theirs[key]}")
    for language in LANGUAGES:
        for key in COUNTS:
            if python["summary"][language][key] != typescript["summary"][language][key]:
                found.append(f"summary {language} {key}")
    return compared, found


@pytest.mark.parametrize("revision", REVISIONS)
def test_the_python_and_typescript_columns_of_a_revision_agree(revision: int) -> None:
    compared, found = differences(read(revision, "python"), read(revision, "typescript"))
    print(f"revision {revision}: {compared} cells compared")  # noqa: T201 - what was counted
    assert compared > 0
    assert found == []


def test_a_difference_between_the_columns_is_found() -> None:
    python = read(REVISIONS[-1], "python")
    typescript = json.loads(json.dumps(read(REVISIONS[-1], "typescript")))
    row = next(r for r in typescript["tasks"] if r["languages"]["cel"]["category"] == "pair")
    row["languages"]["cel"]["pass"] = False
    typescript["summary"]["cel"]["passed"] -= 1
    compared, found = differences(python, typescript)
    assert compared > 0
    assert found == [f"{row['task']} cel pass: True / False", "summary cel passed"]
    typescript["tasks"].pop()
    assert differences(python, typescript) == (0, ["the columns have other tasks"])
