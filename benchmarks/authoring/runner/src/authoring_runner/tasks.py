"""The tasks of the benchmark and the prompt a model is given for one of them.

The task set has revisions. Revision 1 is the task set under ``tasks/``; revision ``n``, from 2
on, is revision ``n - 1`` with the task directories under ``revisions/<n>/<family>/<task-id>/``,
each of which replaces the task of the same identifier or adds one. A run names the revision it
measures in its configuration (``task_set``), and one that names none measures revision 1. The
rules are in ``benchmarks/authoring/README.md``, section "Revisions of the task set"; the checker
reads them the same way (``authoring_checker.revisions``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .jsonvalue import DataError, as_bool, as_list, as_object, as_str, to_json

FAMILIES = ("create", "change", "repair")
TASK_FILE = "task.yaml"
FIRST_REVISION = 1
REVISIONS = "revisions"
NUMBER = re.compile(r"[1-9][0-9]*")


class TaskError(ValueError):
    """A task or a file of the benchmark that cannot be read."""


@dataclass(frozen=True)
class Task:
    """The parts of ``task.yaml`` the runner needs, and where the task lives."""

    id: str
    family: str
    expressions: bool
    outputs: tuple[str, ...]
    inexpressible: tuple[str, ...]
    directory: Path


def load_task(directory: Path) -> Task:
    """Read ``task.yaml`` in ``directory``. Checking the rest of it is the checker's work."""
    path = directory / TASK_FILE
    try:
        raw: object = yaml.safe_load(path.read_text(encoding="utf-8"))
        data = as_object(to_json(raw), f"{directory.name}/task.yaml")
        task_id = as_str(data.get("id"), "id")
        family = as_str(data.get("family"), "family")
        outputs = tuple(as_str(o, "outputs[]") for o in as_list(data.get("outputs"), "outputs"))
        inexpressible = tuple(
            as_str(x, "inexpressible[]")
            for x in as_list(data.get("inexpressible", []), "inexpressible")
        )
        expressions = as_bool(data.get("expressions", False), "expressions")
    except (OSError, yaml.YAMLError, DataError) as error:
        raise TaskError(f"task {directory.name}: {error}") from error
    if task_id != directory.name:
        raise TaskError(f"task {directory.name}: id {task_id!r} is not the directory name")
    if family not in FAMILIES or directory.parent.name != family:
        raise TaskError(f"task {directory.name}: family {family!r} does not match its directory")
    return Task(task_id, family, expressions, outputs, inexpressible, directory)


def revisions(bench: Path) -> tuple[int, ...]:
    """Every revision of the task set, in order, from 1; raises ``TaskError`` when ``tasks/`` is
    missing or ``revisions/`` holds anything but the directories ``2`` to ``n``."""
    if not (bench / "tasks").is_dir():
        raise TaskError(f"{bench / 'tasks'} is not a directory")
    folder = bench / REVISIONS
    found: list[int] = []
    for entry in sorted(folder.iterdir()) if folder.is_dir() else []:
        if not entry.is_dir() or not NUMBER.fullmatch(entry.name) or int(entry.name) <= 1:
            raise TaskError(f"{entry} is not a revision: a directory named by a number from 2")
        found.append(int(entry.name))
    found.sort()
    expected = list(range(FIRST_REVISION + 1, FIRST_REVISION + 1 + len(found)))
    if found != expected:
        raise TaskError(f"the revisions under {folder} are {found}, not {expected}")
    return (FIRST_REVISION, *found)


def _directories(root: Path) -> tuple[dict[str, Path], list[str]]:
    """The task directories ``<family>/<task-id>/`` directly below ``root``, by identifier, and
    what else is there: anything directly below ``root`` but the directory of a family, and
    anything in a family but a directory that holds ``task.yaml``. Nothing is passed over."""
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
                raise TaskError(f"{directory} and {found[directory.name]} share an identifier")
            found[directory.name] = directory
    return found, unexpected


def task_directories(bench: Path, revision: int = FIRST_REVISION) -> dict[str, Path]:
    """The directory of every task of a revision, by identifier, ordered by family and id.

    Raises ``TaskError`` for a revision that does not exist, a revision that changes no task, a
    task that a revision moves to another family, and anything under ``tasks/`` or a revision
    directory that is neither the directory of a family nor, inside one, a directory that holds
    ``task.yaml``.
    """
    known = revisions(bench)
    if revision not in known:
        raise TaskError(f"the task set has no revision {revision}: it has {list(known)}")
    tasks, unexpected = _directories(bench / "tasks")
    if unexpected:
        raise TaskError(unexpected[0])
    for number in range(FIRST_REVISION + 1, revision + 1):
        changed, unexpected = _directories(bench / REVISIONS / str(number))
        if not changed:
            beside = "".join(f"; {entry}" for entry in unexpected[:1])
            raise TaskError(f"revision {number} changes no task{beside}")
        if unexpected:
            raise TaskError(unexpected[0])
        for task_id, directory in changed.items():
            before = tasks.get(task_id)
            if before is not None and before.parent.name != directory.parent.name:
                raise TaskError(f"{directory} moves the task {task_id} to another family")
            tasks[task_id] = directory
    ordered = sorted(tasks.items(), key=lambda item: (item[1].parent.name, item[0]))
    return dict(ordered)


def discover_tasks(
    bench: Path, only: tuple[str, ...] = (), revision: int = FIRST_REVISION
) -> tuple[Task, ...]:
    """Every task of a revision, ordered by family and id; only those named if any are."""
    tasks = tuple(
        load_task(directory)
        for task_id, directory in task_directories(bench, revision).items()
        if not only or task_id in only
    )
    missing = set(only) - {t.id for t in tasks}
    if missing:
        raise TaskError(f"no such tasks: {sorted(missing)}")
    return tasks


def read_tree(root: Path) -> dict[str, str]:
    """Every file under ``root`` by its path relative to ``root``, with ``/`` separators."""
    if not root.is_dir():
        return {}
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def info_string(path: str) -> str:
    """The language tag of the fenced block of a file."""
    suffix = Path(path).suffix.lower()
    return {".yaml": "yaml", ".yml": "yaml", ".json": "json", ".md": "markdown"}.get(suffix, "text")


def file_block(path: str, text: str) -> str:
    """A file in the format the model answers in: a fenced block whose info string names it."""
    fence = "```"
    while fence in text:
        fence += "`"
    body = text if text.endswith("\n") or not text else text + "\n"
    return f"{fence}{info_string(path)} path={path}\n{body}{fence}"


def assemble_prompt(bench: Path, task: Task, language: str) -> str:
    """The first message of a task: preamble, language guide, request, files to return, start.

    Only the guide differs between the languages of one task.
    """
    try:
        preamble = (bench / "preamble.md").read_text(encoding="utf-8").strip()
        guide = (bench / "guides" / f"{language}.md").read_text(encoding="utf-8").strip()
        request = (task.directory / "prompt.md").read_text(encoding="utf-8").strip()
    except OSError as error:
        raise TaskError(f"task {task.id}: {error}") from error
    parts = [preamble, guide, request]
    parts.append(
        "Files to return:\n\n" + "\n".join(f"- `{path}`" for path in task.outputs),
    )
    start = read_tree(task.directory / "start")
    if start:
        parts.append(
            "Starting files:\n\n"
            + "\n\n".join(file_block(path, text) for path, text in start.items())
        )
    return "\n\n".join(parts) + "\n"
