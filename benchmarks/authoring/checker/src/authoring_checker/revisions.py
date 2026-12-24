"""The revisions of the task set: which task directories make up each revision.

Revision 1 is the task set under `tasks/`. Revision `n`, from 2 on, is revision `n - 1` with the
task directories under `revisions/<n>/<family>/<task-id>/`: each replaces the task of the same
identifier, or adds a task when the revision before has none of that identifier. A revision never
changes a task in place, so every earlier revision stays as it was and a run keeps the tasks it
measured. The revisions are numbered from 2 without a gap. The rules are written in
`benchmarks/authoring/README.md`, section "Revisions of the task set".
"""

from __future__ import annotations

import re
from pathlib import Path

TASKS = "tasks"
REVISIONS = "revisions"
FIRST = 1
FAMILIES = ("create", "change", "repair")
NUMBER = re.compile(r"[1-9][0-9]*")


class RevisionError(ValueError):
    """A revision that does not exist, or revisions that are not laid out as the rules say."""


def revisions(bench: Path) -> tuple[int, ...]:
    """Every revision of the task set of the benchmark at `bench`, in order, from 1.

    Raises `RevisionError` when `tasks/` is missing, when `revisions/` holds anything but
    directories named by a number from 2, or when the numbers have a gap.
    """
    if not (bench / TASKS).is_dir():
        raise RevisionError(f"{bench / TASKS} is not a directory")
    folder = bench / REVISIONS
    found: list[int] = []
    for entry in sorted(folder.iterdir()) if folder.is_dir() else []:
        if not entry.is_dir() or not NUMBER.fullmatch(entry.name) or int(entry.name) <= FIRST:
            raise RevisionError(f"{entry} is not a revision: a directory named by a number from 2")
        found.append(int(entry.name))
    found.sort()
    expected = list(range(FIRST + 1, FIRST + 1 + len(found)))
    if found != expected:
        raise RevisionError(f"the revisions under {folder} are {found}, not {expected}")
    return (FIRST, *found)


def latest(bench: Path) -> int:
    """The latest revision of the task set."""
    return revisions(bench)[-1]


def _tasks_of(root: Path) -> dict[str, Path]:
    """The task directories `<family>/<task-id>/` directly below `root`, by identifier."""
    found: dict[str, Path] = {}
    for path in sorted(root.glob("*/*/task.yaml")):
        directory = path.parent
        if directory.parent.name not in FAMILIES:
            raise RevisionError(f"{directory} does not lie in the directory of a family")
        if directory.name in found:
            raise RevisionError(f"{directory} and {found[directory.name]} share an identifier")
        found[directory.name] = directory
    return found


def task_directories(bench: Path, revision: int) -> list[Path]:
    """The task directories of a revision, ordered by family and identifier.

    Raises `RevisionError` for a revision that does not exist, for a revision directory that
    holds no task, and for a task that a revision moves to another family.
    """
    known = revisions(bench)
    if revision not in known:
        raise RevisionError(f"the task set has no revision {revision}: it has {list(known)}")
    tasks = _tasks_of(bench / TASKS)
    for number in range(FIRST + 1, revision + 1):
        changed = _tasks_of(bench / REVISIONS / str(number))
        if not changed:
            raise RevisionError(f"revision {number} changes no task")
        for identifier, directory in changed.items():
            before = tasks.get(identifier)
            if before is not None and before.parent.name != directory.parent.name:
                raise RevisionError(f"{directory} moves the task {identifier} to another family")
            tasks[identifier] = directory
    return sorted(tasks.values(), key=lambda d: (d.parent.name, d.name))
