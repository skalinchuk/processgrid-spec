"""The command line: `authoring-check`.

    authoring-check TASK-DIR --language L [--solution DIR] [--backend B]
    authoring-check expressions [--revision N | --tasks DIR] --out FILE
    authoring-check eligibility [--revision N | --tasks DIR] [--jobs FILE] --out FILE
    authoring-check task-set --language L [--backend B] [--revision N | --tasks DIR] [--out FILE]
    authoring-check conformance [--out-dir DIR] [--check]
    authoring-check engine

The first form checks a solution (by default the reference solution of the language) and prints
the result as JSON; it exits 0 when the task is solved and 1 when not. `--backend` names what
decides validity and behaviour: `reference` (the default) or `processgrid`, for CEL.
`expressions` writes every expression of the paired controls with its scope, as jobs
(`expression-jobs.schema.json`). `eligibility` writes the table of every task and language of the
task set, judging the pairs from the jobs, derived or read with `--jobs`; it exits 0 when every
pair passed and no cell is missing, and 1 otherwise. Both read the tasks below `--tasks`, by
default `tasks/` (revision 1, written without a revision as the first tables were), or the tasks
of the revision `--revision N` of the task set, which the file they write then names; jobs read
with `--jobs` must name the same revision. `conformance` runs the validation cases the
checker implements and writes the result files, or with `--check` compares them with the files of
the repository; it exits 1 when a case fails or a file differs. `task-set` judges every reference
solution, alternative and wrong solution of a revision of the task set (by default the latest),
or of the tasks below `--tasks`, with a backend, prints the counts and every disagreement, and
exits 1 when there is one or nothing to judge. `engine` prints the pin of
the `processgrid` backend and whether its engine can be used here: it exits 0 when it can, 1 when
it cannot (the wheel is not on this machine, or uv is missing) and 2 when the pin itself is
broken: it cannot be read, or the wheel's SHA-256 is not the one the lock pins. Every form exits 2
on a usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from authoring_checker.backends import BACKENDS, PROCESSGRID, REFERENCE, serves
from authoring_checker.check import check_solution
from authoring_checker.conformance import DETAILS_PATH, RESULT_PATH, render, run_suite
from authoring_checker.eligibility import eligibility, matrix
from authoring_checker.engine import BackendError, project_of, read_pin, unavailable
from authoring_checker.jobs import Job, all_jobs
from authoring_checker.jobs import task_directories as below
from authoring_checker.jsondata import Json
from authoring_checker.languages import LANGUAGES
from authoring_checker.revisions import RevisionError, latest, task_directories
from authoring_checker.spec import SpecError, find_spec_root
from authoring_checker.task import TaskError, read_tree
from authoring_checker.taskset import KINDS, EmptyTaskSetError, checker_of, judge_task_set

USAGE = 2


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)  # noqa: T201
        raise SystemExit(USAGE)


def _check(arguments: Sequence[str]) -> int:
    parser = _Parser(prog="authoring-check", description="Check a solution of a task.")
    parser.add_argument("task", type=Path, help="the task directory")
    parser.add_argument("--language", required=True, choices=LANGUAGES)
    parser.add_argument("--solution", type=Path, help="the directory of the solution's files")
    parser.add_argument("--backend", choices=BACKENDS, default=REFERENCE)
    options = parser.parse_args(arguments)
    task: Path = options.task
    if not (task / "task.yaml").is_file():
        parser.error(f"{task} is not a task directory")
    solution: Path = options.solution or task / "solutions" / options.language
    if not solution.is_dir():
        parser.error(f"{solution} is not a directory")
    try:
        serves(options.backend, options.language)
    except ValueError as error:
        parser.error(str(error))
    result = check_solution(task, options.language, read_tree(solution), backend=options.backend)
    print(json.dumps(result.to_json(), indent=2, ensure_ascii=False))  # noqa: T201
    return 0 if result.solved else 1


def _tasks(parser: _Parser, given: Path | None) -> tuple[Path, Path]:
    root = find_spec_root(*([given] if given else []))
    tasks = given or root / "benchmarks" / "authoring" / "tasks"
    if not tasks.is_dir():
        parser.error(f"{tasks} is not a directory")
    return root, tasks


def _write(path: Path, document: dict[str, Json]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(document), encoding="utf-8")


def _chosen_tasks(parser: _Parser) -> None:
    chosen = parser.add_mutually_exclusive_group()
    chosen.add_argument("--revision", type=int, help="the tasks of this revision of the task set")
    chosen.add_argument("--tasks", type=Path, help="the directory of the tasks")


def _tasks_of(parser: _Parser, options: argparse.Namespace) -> tuple[Path, list[Path], int | None]:
    """The specification root, the task directories and the revision named, if one is."""
    revision: int | None = options.revision
    if revision is None:
        root, tasks = _tasks(parser, options.tasks)
        return root, list(below(tasks)), None
    root = find_spec_root()
    try:
        return root, task_directories(root / "benchmarks" / "authoring", revision), revision
    except RevisionError as error:
        parser.error(str(error))
        raise  # pragma: no cover - parser.error exits


def _expressions(arguments: Sequence[str]) -> int:
    parser = _Parser(
        prog="authoring-check expressions",
        description="Write every expression of the paired controls, with its scope, as jobs.",
    )
    _chosen_tasks(parser)
    parser.add_argument("--out", type=Path, required=True, help="the file to write")
    options = parser.parse_args(arguments)
    root, tasks, revision = _tasks_of(parser, options)
    if not tasks:
        parser.error("there is no task to derive jobs from")
    jobs = all_jobs(tasks, root)
    head: dict[str, Json] = {} if revision is None else {"revision": revision}
    _write(options.out, {"formatVersion": 1, **head, "jobs": cast("Json", jobs)})
    named = "" if revision is None else f" of revision {revision}"
    print(f"{len(jobs)} jobs of {len(tasks)} tasks{named}")  # noqa: T201
    return 0


def _eligibility(arguments: Sequence[str]) -> int:
    parser = _Parser(prog="authoring-check eligibility", description="Run the paired controls.")
    _chosen_tasks(parser)
    parser.add_argument("--jobs", type=Path, help="judge these jobs instead of deriving them")
    parser.add_argument("--out", type=Path, required=True, help="the file to write")
    options = parser.parse_args(arguments)
    root, tasks, revision = _tasks_of(parser, options)
    if not tasks:
        parser.error("there is no task to enumerate the cells from")
    if options.jobs is not None:
        document = json.loads(Path(options.jobs).read_text(encoding="utf-8"))
        if document.get("revision") != revision:
            parser.error(
                f"the jobs in {options.jobs} are of revision {document.get('revision')}, "
                f"not of revision {revision}"
            )
        jobs = cast("list[Job]", document["jobs"])
    else:
        jobs = all_jobs(tasks, root)
    table = eligibility(jobs, matrix(tasks), revision)
    _write(options.out, table)
    summary = cast("dict[str, dict[str, int | bool]]", table["summary"])
    if revision is not None:
        print(f"revision {revision}: {len(tasks)} tasks, {len(jobs)} jobs")  # noqa: T201
    for language, counts in summary.items():
        print(  # noqa: T201
            f"{language}: {counts['passed']} of {counts['pairs']} pairs pass; "
            f"{counts['inexpressible']} inexpressible, {counts['noExpression']} without an "
            f"expression, {counts['missing']} missing, of {counts['cells']} cells"
        )
    return 0 if all(counts["allPassed"] for counts in summary.values()) else 1


def _task_set(arguments: Sequence[str]) -> int:
    parser = _Parser(
        prog="authoring-check task-set",
        description="Judge every solution of the task set with a backend.",
    )
    parser.add_argument("--language", required=True, choices=LANGUAGES)
    parser.add_argument("--backend", choices=BACKENDS, default=REFERENCE)
    chosen = parser.add_mutually_exclusive_group()
    chosen.add_argument(
        "--revision", type=int, help="the revision of the task set (default: the latest)"
    )
    chosen.add_argument("--tasks", type=Path, help="judge the tasks below this directory instead")
    parser.add_argument("--out", type=Path, help="write the table to this file")
    options = parser.parse_args(arguments)
    try:
        serves(options.backend, options.language)
    except ValueError as error:
        parser.error(str(error))
    head: dict[str, Json] = {"backend": options.backend}
    tasks: Path | list[Path]
    if options.tasks is not None:
        root, tasks = _tasks(parser, options.tasks)
        named = ""
    else:
        root = find_spec_root()
        bench = root / "benchmarks" / "authoring"
        try:
            revision = latest(bench) if options.revision is None else options.revision
            tasks = task_directories(bench, revision)
        except RevisionError as error:
            parser.error(str(error))
            return USAGE  # pragma: no cover - parser.error exits
        head["revision"] = revision
        named = f" at revision {revision}"
    try:
        table = judge_task_set(tasks, options.language, checker_of(options.backend, root))
    except EmptyTaskSetError as error:
        print(f"authoring-check task-set: nothing to judge: {error}")  # noqa: T201
        return 1
    if options.backend == PROCESSGRID:
        head["engine"] = read_pin(project_of(root)).to_json()
    table = {**head, **table}
    if options.out is not None:
        _write(options.out, table)
    for row in cast("list[dict[str, Json]]", table["tasks"]):
        for member in cast("list[dict[str, Json]]", row["members"]):
            if member.get("problem") is not None:
                where = f"{row['task']} {member['kind']} {member['name']}"
                label = "UNDECIDED" if member.get("undecided") is True else "DISAGREES"
                print(f"{label} {where}: {member['problem']}")  # noqa: T201
    summary = cast("dict[str, Json]", table["summary"])
    counts = ", ".join(
        f"{kind} {cast('dict[str, int]', summary[kind])['agree']} of "
        f"{cast('dict[str, int]', summary[kind])['judged']}"
        for kind in (*KINDS, "pairs")
    )
    print(  # noqa: T201
        f"task-set {options.language} with {options.backend}{named}: {summary['tasks']} tasks, "
        f"{summary['inexpressible']} inexpressible; agree: {counts}; "
        f"{summary['disagreements']} disagreements, {summary['undecided']} of them undecided"
    )
    return 0 if summary["eligible"] is True else 1


def _engine(arguments: Sequence[str]) -> int:
    parser = _Parser(
        prog="authoring-check engine",
        description="Print the pin of the processgrid backend and whether it can be used here.",
    )
    parser.parse_args(arguments)
    project = project_of(find_spec_root())
    pin = read_pin(project)
    print(  # noqa: T201
        f"processgrid {pin.version}, sha256 {pin.sha256}, from {pin.to_json()['source']}, "
        f"a deadline of {pin.timeout:g} seconds a request"
    )
    reason = unavailable(project)
    if reason is not None:
        print(f"not available: {reason}")  # noqa: T201
        return 1
    print("available")  # noqa: T201
    return 0


def _conformance(arguments: Sequence[str]) -> int:
    parser = _Parser(
        prog="authoring-check conformance",
        description="Run the validation cases whose rules the checker implements.",
    )
    parser.add_argument("--out-dir", type=Path, help="write the result files under DIR")
    parser.add_argument("--check", action="store_true", help="compare with the committed files")
    options = parser.parse_args(arguments)
    root = find_spec_root()
    run = run_suite(root)
    files = {RESULT_PATH: render(run.result()), DETAILS_PATH: render(run.details())}
    status = 0
    for outcome in run.failed:
        print(f"FAIL {outcome.id}: {'; '.join(outcome.differences)}")  # noqa: T201
        status = 1
    target: Path = options.out_dir or root
    for path, text in files.items():
        destination = target / path
        if options.check:
            current = destination.read_text(encoding="utf-8") if destination.is_file() else None
            if current != text:
                print(f"{path}: differs from what the checker writes")  # noqa: T201
                status = 1
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(text, encoding="utf-8")
    executed = len(run.executed)
    print(  # noqa: T201
        f"conformance: {executed} cases executed, {executed - len(run.failed)} pass, "
        f"{len(run.outcomes) - executed} not executed"
    )
    return status


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line; return the exit status."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    commands = {
        "eligibility": _eligibility,
        "expressions": _expressions,
        "conformance": _conformance,
        "task-set": _task_set,
        "engine": _engine,
    }
    try:
        if arguments and arguments[0] in commands:
            return commands[arguments[0]](arguments[1:])
        return _check(arguments)
    except (SpecError, TaskError, BackendError) as error:
        print(f"authoring-check: {error}", file=sys.stderr)  # noqa: T201
        return USAGE


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
