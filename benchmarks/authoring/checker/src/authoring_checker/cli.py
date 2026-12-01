"""The command line: `authoring-check`.

    authoring-check TASK-DIR --language L [--solution DIR]
    authoring-check expressions [--tasks DIR] --out FILE
    authoring-check eligibility [--tasks DIR] [--jobs FILE] --out FILE
    authoring-check conformance [--out-dir DIR] [--check]

The first form checks a solution (by default the reference solution of the language) and prints
the result as JSON; it exits 0 when the task is solved and 1 when not. `expressions` writes
every expression of the paired controls with its scope, as jobs (`expression-jobs.schema.json`).
`eligibility` writes the table of every task and language of the task set, judging the pairs from
the jobs, derived or read with `--jobs`; it exits 0 when every pair passed and no cell is missing,
and 1 otherwise. `conformance` runs the validation cases the checker
implements and writes the result files, or with `--check` compares them with the files of the
repository; it exits 1 when a case fails or a file differs. Every form exits 2 on a usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from authoring_checker.check import check_solution
from authoring_checker.conformance import DETAILS_PATH, RESULT_PATH, render, run_suite
from authoring_checker.eligibility import eligibility, matrix
from authoring_checker.jobs import Job, all_jobs
from authoring_checker.jsondata import Json
from authoring_checker.languages import LANGUAGES
from authoring_checker.spec import SpecError, find_spec_root
from authoring_checker.task import TaskError, read_tree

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
    options = parser.parse_args(arguments)
    task: Path = options.task
    if not (task / "task.yaml").is_file():
        parser.error(f"{task} is not a task directory")
    solution: Path = options.solution or task / "solutions" / options.language
    if not solution.is_dir():
        parser.error(f"{solution} is not a directory")
    result = check_solution(task, options.language, read_tree(solution))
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


def _expressions(arguments: Sequence[str]) -> int:
    parser = _Parser(
        prog="authoring-check expressions",
        description="Write every expression of the paired controls, with its scope, as jobs.",
    )
    parser.add_argument("--tasks", type=Path, help="the directory of the tasks")
    parser.add_argument("--out", type=Path, required=True, help="the file to write")
    options = parser.parse_args(arguments)
    root, tasks = _tasks(parser, options.tasks)
    jobs = all_jobs(tasks, root)
    _write(options.out, {"formatVersion": 1, "jobs": cast("Json", jobs)})
    print(f"{len(jobs)} jobs")  # noqa: T201
    return 0


def _eligibility(arguments: Sequence[str]) -> int:
    parser = _Parser(prog="authoring-check eligibility", description="Run the paired controls.")
    parser.add_argument("--tasks", type=Path, help="the directory of the tasks")
    parser.add_argument("--jobs", type=Path, help="judge these jobs instead of deriving them")
    parser.add_argument("--out", type=Path, required=True, help="the file to write")
    options = parser.parse_args(arguments)
    root, tasks = _tasks(parser, options.tasks)
    if options.jobs is not None:
        document = json.loads(Path(options.jobs).read_text(encoding="utf-8"))
        jobs = cast("list[Job]", document["jobs"])
    else:
        jobs = all_jobs(tasks, root)
    table = eligibility(jobs, matrix(tasks))
    _write(options.out, table)
    summary = cast("dict[str, dict[str, int | bool]]", table["summary"])
    for language, counts in summary.items():
        print(  # noqa: T201
            f"{language}: {counts['passed']} of {counts['pairs']} pairs pass; "
            f"{counts['inexpressible']} inexpressible, {counts['noExpression']} without an "
            f"expression, {counts['missing']} missing, of {counts['cells']} cells"
        )
    return 0 if all(counts["allPassed"] for counts in summary.values()) else 1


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
    }
    try:
        if arguments and arguments[0] in commands:
            return commands[arguments[0]](arguments[1:])
        return _check(arguments)
    except (SpecError, TaskError) as error:
        print(f"authoring-check: {error}", file=sys.stderr)  # noqa: T201
        return USAGE


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
