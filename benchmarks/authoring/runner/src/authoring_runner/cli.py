"""The command line: ``authoring-run run``, ``rescore``, ``committed``, ``taxonomy``, ``config``."""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from .checking import CheckerUnavailableError, CheckFunction, load_reference_checker
from .committed import Checks, check_committed
from .config import ConfigError, load_config, readiness_problems
from .evidence import EvidenceError, RunSpec, recorded_answers
from .jsonvalue import DataError, JsonObject, as_object, dumps
from .loop import RunError, rescore, run_benchmark
from .model import Model
from .provenance import (
    CommandRunner,
    Git,
    ProvenanceError,
    Replayer,
    record_start,
    repository_root,
    run_command,
    run_git,
)
from .providers import Secrets, Transport
from .recording import Recorder
from .registry import build_model
from .tasks import TaskError, discover_tasks
from .taxonomy import TaxonomyError, write_taxonomy

EXIT_OK = 0
EXIT_INCOMPLETE = 1
EXIT_USAGE = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="authoring-run", description="Run and score the authoring benchmark."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the benchmark, or continue a stopped run")
    run.add_argument("--config", type=Path, required=True, help="configuration file")
    run.add_argument(
        "--bench", type=Path, help="benchmark directory (default: the configuration's directory)"
    )
    run.add_argument("--results", type=Path, required=True, help="results directory of the run")
    run.add_argument("--task", action="append", default=[], help="run only this task (repeat)")
    again = commands.add_parser("rescore", help="recompute the numbers of a recorded run")
    again.add_argument("--results", type=Path, required=True, help="results directory of a run")
    again.add_argument("--bench", type=Path, required=True, help="benchmark directory")
    again.add_argument(
        "--output", default="rescore.json", help="file name in the results directory"
    )
    again.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 unless the numbers are those of the recorded scores.json",
    )
    committed = commands.add_parser(
        "committed", help="check the index of the committed runs and re-score every run"
    )
    committed.add_argument(
        "--results", type=Path, required=True, help="the directory of the committed runs"
    )
    committed.add_argument("--bench", type=Path, required=True, help="benchmark directory")
    taxonomy = commands.add_parser(
        "taxonomy", help="count the recorded diagnostics of a run by kind (Markdown)"
    )
    taxonomy.add_argument("--results", type=Path, required=True, help="results directory of a run")
    show = commands.add_parser("config", help="check a configuration and say what is missing")
    show.add_argument("--config", type=Path, required=True, help="configuration file")
    return parser


def _summary(scores: JsonObject, out: TextIO) -> None:
    out.write("language  P(frontier)  F(frontier)  P(small)  F(small)\n")
    by_language = as_object(scores.get("by_language"), "by_language")
    for language, tiers in by_language.items():
        data = as_object(tiers, language)
        frontier = as_object(data.get("frontier"), "frontier")
        small = as_object(data.get("small"), "small")
        cells = [
            "-" if value is None else f"{value}"
            for value in (frontier.get("P"), frontier.get("F"), small.get("P"), small.get("F"))
        ]
        out.write(f"{language:<9} " + "  ".join(f"{c:>11}" for c in cells) + "\n")
    totals = as_object(scores.get("totals"), "totals")
    out.write(
        f"status {scores.get('status')}, {totals.get('calls')} calls, "
        f"{totals.get('input_tokens')}+{totals.get('output_tokens')} tokens, "
        f"{totals.get('cost_usd')} USD\n"
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    check: CheckFunction | None = None,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    out: TextIO | None = None,
    err: TextIO | None = None,
    git: Git = run_git,
    command: CommandRunner = run_command,
) -> int:
    """Run a command; the keyword arguments stand in for the world in tests."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    args = _parser().parse_args(argv)
    try:
        if args.command == "config":
            config = load_config(args.config)
            problems = readiness_problems(config)
            for problem in problems:
                stdout.write(problem + "\n")
            stdout.write(
                f"{len(config.models)} models, cap {config.spend_cap_usd:.2f} USD: "
                f"{'ready' if not problems else 'not ready'}\n"
            )
            return EXIT_OK if not problems else EXIT_INCOMPLETE
        if args.command == "taxonomy":
            try:
                write_taxonomy(args.results, stdout)
            except TaxonomyError as error:
                stderr.write(f"{error}\n")
                return EXIT_USAGE
            return EXIT_OK
        checker = check if check is not None else load_reference_checker()
        secrets = Secrets()
        recorder = Recorder(args.results, secrets, stream=stderr)
        if args.command in ("rescore", "committed"):
            return _rescore_command(args, checker, recorder, stdout, Tools(git, command))
        config = load_config(args.config)
        bench = args.bench if args.bench is not None else config.base_dir
        tasks = discover_tasks(bench, tuple(args.task))
        models: dict[str, Model] = {
            m.name: build_model(
                config,
                m,
                env=env if env is not None else os.environ,
                secrets=secrets,
                bench=bench,
                transport=transport,
                sleep=sleep,
            )
            for m in config.models
        }
        provenance = record_start(
            bench, args.results, args.config, resuming=recorder.read_run() is not None, git=git
        )
        recorder.log(f"run at tree {provenance.tree} of the repository")
        outcome = run_benchmark(
            config, bench, tasks=tasks, models=models, check=checker, recorder=recorder
        )
        _summary(outcome.scores, stdout)
    except (
        ConfigError,
        TaskError,
        RunError,
        CheckerUnavailableError,
        DataError,
        ProvenanceError,
    ) as error:
        stderr.write(f"authoring-run: {error}\n")
        return EXIT_USAGE
    return EXIT_OK if outcome.status == "complete" else EXIT_INCOMPLETE


@dataclass(frozen=True)
class Tools:
    """The programs the runner starts: git, and the runner of another revision."""

    git: Git
    command: CommandRunner


def _rescore_command(
    args: argparse.Namespace,
    checker: CheckFunction,
    recorder: Recorder,
    stdout: TextIO,
    tools: Tools,
) -> int:
    """``rescore``, with or without ``--check``, and ``committed``."""
    if args.command == "committed":
        root = repository_root(args.results, tools.git)
        with Replayer(root, stdout, git=tools.git, command=tools.command) as replay:
            checks = Checks(
                audit=lambda run: _audit(run, recorder.secrets, stdout),
                replay=replay,
                rescore_here=lambda run: (
                    _rescore_check(run, args.bench, checker, recorder.secrets, stdout) == EXIT_OK
                ),
            )
            ok = check_committed(args.results, checks, stdout)
        return EXIT_OK if ok else EXIT_INCOMPLETE
    if args.check:
        return _rescore_check(args.results, args.bench, checker, recorder.secrets, stdout)
    try:
        scores = rescore(args.bench, checker, recorder)
    except EvidenceError as error:
        return _report_evidence(args.results, error, stdout)
    path = recorder.write_scores(scores, Path(args.output).name)
    stdout.write(f"wrote {path}\n")
    _summary(scores, stdout)
    return EXIT_OK


def _rescore_check(
    results: Path, bench: Path, checker: CheckFunction, secrets: Secrets, stdout: TextIO
) -> int:
    """Re-score a recorded run and compare the numbers with its scores.json."""
    try:
        scores = rescore(bench, checker, Recorder(results, secrets, stream=stdout))
    except EvidenceError as error:
        return _report_evidence(results, error, stdout)
    return _check_scores(results, scores, stdout)


def _audit(results: Path, secrets: Secrets, stdout: TextIO) -> bool:
    """Whether every recorded round agrees with its response body, as the current runner reads
    it; no checker is needed."""
    recorder = Recorder(results, secrets, stream=stdout)
    run = recorder.read_run()
    try:
        if run is None:
            raise DataError("no run.json")
        recorded_answers(RunSpec.from_json(run), recorder)
    except DataError as error:
        stdout.write(f"{results}: {error}\n")
        return False
    except EvidenceError as error:
        _report_evidence(results, error, stdout)
        return False
    stdout.write(f"{results}: the recordings agree with their responses\n")
    return True


def _report_evidence(results: Path, error: EvidenceError, stdout: TextIO) -> int:
    """Name every recorded round whose copies disagree with its recorded response."""
    for problem in error.problems:
        stdout.write(f"{results / problem}\n")
    stdout.write(f"{results}: {error}\n")
    return EXIT_INCOMPLETE


def _check_scores(results: Path, scores: JsonObject, stdout: TextIO) -> int:
    """Compare recomputed numbers with the recorded scores.json, byte for byte."""
    recorded = results / "scores.json"
    try:
        text = recorded.read_text(encoding="utf-8")
    except OSError as error:
        stdout.write(f"{recorded}: cannot be read: {error.strerror}\n")
        return EXIT_INCOMPLETE
    if text == dumps(scores):
        stdout.write(f"{recorded}: the recordings give the same numbers\n")
        return EXIT_OK
    stdout.write(f"{recorded}: differs from the numbers the recordings give\n")
    return EXIT_INCOMPLETE
