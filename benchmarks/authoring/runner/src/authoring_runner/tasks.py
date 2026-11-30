"""The tasks of the benchmark and the prompt a model is given for one of them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .jsonvalue import DataError, as_bool, as_list, as_object, as_str, to_json

FAMILIES = ("create", "change", "repair")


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
    path = directory / "task.yaml"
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


def discover_tasks(bench: Path, only: tuple[str, ...] = ()) -> tuple[Task, ...]:
    """Every task under ``bench/tasks``, ordered by family and id; only those named if any are."""
    tasks = tuple(
        load_task(path.parent)
        for path in sorted((bench / "tasks").glob("*/*/task.yaml"))
        if not only or path.parent.name in only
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
