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
TASK_FILE = "task.yaml"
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


def _tasks_of(root: Path) -> tuple[dict[str, Path], list[str]]:
    """The task directories `<family>/<task-id>/` directly below `root`, by identifier, and what
    else is there: anything directly below `root` but the directory of a family, and anything in
    a family but a directory that holds `task.yaml`. Nothing below `root` is passed over."""
    found: dict[str, Path] = {}
    unexpected: list[str] = []
    for family in sorted(root.iterdir()) if root.is_dir() else []:
        if not family.is_dir() or family.name not in FAMILIES:
            unexpected.append(f"{family} is not the directory of a family: one of {FAMILIES}")
            continue
        for directory in sorted(family.iterdir()):
            if not directory.is_dir() or not (directory / TASK_FILE).is_file():
                unexpected.append(f"{directory} is not a task directory: it holds no {TASK_FILE}")
                continue
            if directory.name in found:
                raise RevisionError(f"{directory} and {found[directory.name]} share an identifier")
            found[directory.name] = directory
    return found, unexpected


def task_directories(bench: Path, revision: int) -> list[Path]:
    """The task directories of a revision, ordered by family and identifier.

    Raises `RevisionError` for a revision that does not exist, for a revision directory that
    holds no task, for a task that a revision moves to another family, and for anything under
    `tasks/` or a revision directory that is neither the directory of a family nor, inside one,
    a directory that holds `task.yaml`.
    """
    known = revisions(bench)
    if revision not in known:
        raise RevisionError(f"the task set has no revision {revision}: it has {list(known)}")
    tasks, unexpected = _tasks_of(bench / TASKS)
    if unexpected:
        raise RevisionError(unexpected[0])
    for number in range(FIRST + 1, revision + 1):
        changed, unexpected = _tasks_of(bench / REVISIONS / str(number))
        if not changed:
            beside = "".join(f"; {entry}" for entry in unexpected[:1])
            raise RevisionError(f"revision {number} changes no task{beside}")
        if unexpected:
            raise RevisionError(unexpected[0])
        for identifier, directory in changed.items():
            before = tasks.get(identifier)
            if before is not None and before.parent.name != directory.parent.name:
                raise RevisionError(f"{directory} moves the task {identifier} to another family")
            tasks[identifier] = directory
    return sorted(tasks.values(), key=lambda d: (d.parent.name, d.name))
