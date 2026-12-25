"""Command line: ``check``, ``api``, ``evals``, ``generate``, ``pins``, ``fmt``, ``validate``."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from pgspec import __version__
from pgspec.check import Report, run_check, run_format, write_results
from pgspec.diagnostics import load_table
from pgspec.findings import Code, Finding
from pgspec.generate import GenerationError, differences, generate, write
from pgspec.pairs import PairError
from pgspec.pins import rewrite_pins
from pgspec.repo import RepositoryError, find_root, list_files
from pgspec.schemas import load_schemas
from pgspec.validate import (
    SelectionError,
    kind_schema,
    render_text,
    report_document,
    schema_path,
    validate_file,
)

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_INTERNAL = 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pgspec", description="Validate the specification repository."
    )
    parser.add_argument("--version", action="version", version=f"pgspec {__version__}")
    # The option is accepted before and after the command; SUPPRESS keeps the value given
    # before the command from being overwritten by the default of the one after it.
    parser.add_argument("--root", type=Path, help="repository root (default: found from here)")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    check = commands.add_parser(
        "check",
        parents=[common],
        help="check schemas, examples, conformance cases and formatting",
    )
    check.add_argument(
        "--results", type=Path, metavar="FILE", help="write one JSON record per example and case"
    )
    commands.add_parser(
        "api",
        parents=[common],
        help="lint the control-API contract and check the http cases against it",
    )
    commands.add_parser(
        "evals",
        parents=[common],
        help="check the eval cases: what they give, the rules they cite and what they expect",
    )
    generate = commands.add_parser(
        "generate",
        parents=[common],
        help="write the generated cases, the result file and the coverage report",
    )
    generate.add_argument(
        "--check",
        action="store_true",
        help="change nothing; report every generated file that differs from the committed one",
    )
    generate.add_argument(
        "--out", type=Path, metavar="DIR", help="write into DIR instead of the repository"
    )
    pins = commands.add_parser(
        "pins",
        parents=[common],
        help="set the pins of the decide cases to what their manifests give",
    )
    pins.add_argument("--check", action="store_true", help="report only, change nothing")
    fmt = commands.add_parser(
        "fmt", parents=[common], help="rewrite JSON and YAML files into canonical form"
    )
    fmt.add_argument("--check", action="store_true", help="report only, change nothing")
    validate = commands.add_parser(
        "validate",
        parents=[common],
        help="validate manifests or other documents against the schemas",
        description=(
            "Validate each FILE, JSON or YAML, against a schema of the specification: that "
            "of its kind, or the envelope when it names none. Prints a JSON report; exits "
            "0 when every file is valid, 1 when any file has a diagnostic, 2 on a usage "
            "error, 3 on an internal error."
        ),
    )
    selection = validate.add_mutually_exclusive_group()
    selection.add_argument(
        "--kind", metavar="KIND", help="validate every file as a manifest of this kind"
    )
    selection.add_argument(
        "--schema",
        metavar="PATH",
        help="validate every file against this schema, a path in the repository",
    )
    validate.add_argument(
        "--format",
        choices=("json", "text"),
        default="json",
        help="json (default): the report; text: one line per diagnostic",
    )
    validate.add_argument("files", nargs="+", type=Path, metavar="FILE")
    return parser


def _emit(report: Report, label: str, summary: str) -> int:
    findings = report.sorted_findings()
    for finding in findings:
        print(finding.render())  # noqa: T201 - findings are the output of this program
    print(f"{label}: {summary}")  # noqa: T201 - the summary is the output of this program
    return EXIT_FINDINGS if findings else EXIT_OK


def _generate(arguments: argparse.Namespace, root: Path) -> int:
    try:
        generated = generate(root)
    except (GenerationError, PairError) as error:
        print(f"pgspec generate: {error}", file=sys.stderr)  # noqa: T201 - the error is the output
        return EXIT_FINDINGS
    rules, cited, engine_tested = generated.host_rules
    print(  # noqa: T201 - the count is part of the output of this program
        f"pgspec generate: {rules} host rules; {cited} cited by http, eval and decide cases; "
        f"{engine_tested} engine-tested; {generated.operations} operations of the control API, "
        "each with an http case that succeeds and one that fails"
    )
    if arguments.check:
        differing = differences(generated, root)
        for line in differing:
            print(line)  # noqa: T201 - the differences are the output of this program
        count = len(generated.files)
        # The lines of a diff are indented; every other line is one file that differs.
        files = sum(1 for line in differing if not line.startswith(" "))
        print(f"pgspec generate --check: {files} differences; {count} generated files")  # noqa: T201
        return EXIT_FINDINGS if differing else EXIT_OK
    out: Path | None = arguments.out
    target = root if out is None else out
    for path in write(generated, target, remove_stale=out is None):
        print(f"wrote {path}")  # noqa: T201 - progress is the output of this program
    return EXIT_OK


def _pins(arguments: argparse.Namespace, root: Path) -> int:
    check_only: bool = arguments.check
    changed = rewrite_pins(root, list_files(root), write=not check_only)
    verb = "differs" if check_only else "rewrote"
    for path in changed:
        print(f"{verb} {path}")  # noqa: T201 - progress is the output of this program
    print(f"pgspec pins: {len(changed)} cases with other pins")  # noqa: T201 - the summary
    return EXIT_FINDINGS if check_only and changed else EXIT_OK


def _validate(arguments: argparse.Namespace, root: Path) -> int:
    schemas, _findings, _count = load_schemas(root, list_files(root))
    table = load_table(root)
    kind: str | None = arguments.kind
    named: str | None = arguments.schema
    try:
        schema = kind_schema(kind) if kind else schema_path(named, schemas) if named else None
    except SelectionError as error:
        print(f"pgspec validate: {error}", file=sys.stderr)  # noqa: T201 - usage error
        return EXIT_USAGE
    files = [validate_file(path, schema, schemas, table) for path in arguments.files]
    if arguments.format == "text":
        for line in render_text(files):
            print(line)  # noqa: T201 - the diagnostics are the output of this program
    else:
        text = json.dumps(report_document(files), indent=2, ensure_ascii=False)
        print(text)  # noqa: T201 - the report is the output of this program
    return EXIT_FINDINGS if any(file.diagnostics for file in files) else EXIT_OK


def _api(root: Path) -> int:
    # Imported here: the OpenAPI library is needed by this command only.
    from pgspec.api import run_api  # noqa: PLC0415

    files = list_files(root)
    schemas, _findings, _count = load_schemas(root, files)
    report = run_api(root, files, schemas)
    findings = sorted(
        set(report.findings), key=lambda f: (f.path, f.pointer or "", f.code.value, f.message)
    )
    for finding in findings:
        print(finding.render())  # noqa: T201 - findings are the output of this program
    print(f"pgspec api: {report.summary()}")  # noqa: T201 - the summary is the output
    return EXIT_FINDINGS if findings else EXIT_OK


def _evals(root: Path) -> int:
    # Imported here: the module needs the OpenAPI library, as `api` does.
    from pgspec.eval_cases import check_eval_cases  # noqa: PLC0415

    files = list_files(root)
    schemas, _findings, _count = load_schemas(root, files)
    report = check_eval_cases(root, files, schemas, load_table(root))
    findings = sorted(
        set(report.findings), key=lambda f: (f.path, f.pointer or "", f.code.value, f.message)
    )
    for finding in findings:
        print(finding.render())  # noqa: T201 - findings are the output of this program
    print(f"pgspec evals: {report.summary()}")  # noqa: T201 - the summary is the output
    return EXIT_FINDINGS if findings else EXIT_OK


def _run(arguments: argparse.Namespace, root: Path) -> int:
    commands = {"api": _api, "evals": _evals}
    if arguments.command in commands:
        return commands[arguments.command](root)
    if arguments.command == "pins":
        return _pins(arguments, root)
    if arguments.command == "validate":
        return _validate(arguments, root)
    if arguments.command == "generate":
        return _generate(arguments, root)
    if arguments.command == "check":
        report = run_check(root)
        results: Path | None = arguments.results
        if results is not None:
            write_results(report, results)
        return _emit(report, "pgspec check", report.summary())
    check_only: bool = arguments.check
    report = run_format(root, rewrite=not check_only)
    for path in report.rewritten:
        print(f"formatted {path}")  # noqa: T201 - progress is the output of this program
    summary = f"{len(report.sorted_findings())} findings; {report.formatted_files} formatted files"
    return _emit(report, "pgspec fmt", summary)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return the exit status."""
    arguments = _parser().parse_args(argv)
    root: Path | None = arguments.root
    if root is None:
        try:
            root = find_root(Path(__file__).parent, Path.cwd())
        except RepositoryError as error:
            print(f"pgspec: no repository root: {error}", file=sys.stderr)  # noqa: T201 - usage error
            return EXIT_USAGE
    try:
        return _run(arguments, root)
    except Exception as error:
        # Whatever a file contains, the outcome of the program is findings and an exit
        # status, never a traceback. An error nothing else handled is a defect of the
        # checker; it is reported as such, with a status of its own, because the run is
        # incomplete: neither "no findings" nor the findings printed so far can be trusted.
        detail = " ".join(f"{type(error).__name__}: {error}".split())
        message = f"internal error, nothing was checked completely: {detail}"
        print(Finding(".", Code.INTERNAL_ERROR, message).render())  # noqa: T201 - a finding
        return EXIT_INTERNAL
