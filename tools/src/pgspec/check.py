"""The whole check: schemas, examples, cases and formatting."""

import json
from dataclasses import dataclass, field
from pathlib import Path

from pgspec.config import LIBRARY_ROOT
from pgspec.diagnostics import DiagnosticTable, TableError, load_table
from pgspec.documents import JsonValue
from pgspec.examples import Outcome, check_cases, check_examples, load_index
from pgspec.findings import Code, Finding
from pgspec.formatting import check_file, format_file, is_data
from pgspec.histories import check_histories
from pgspec.normalisation import PairReport
from pgspec.normalisation import run as check_normalisation_pairs
from pgspec.packages import check_packages
from pgspec.pins import check_pins
from pgspec.repo import RepositoryError, list_files
from pgspec.schemas import load_schemas


@dataclass
class Report:
    """The findings of a run and the number of items it looked at."""

    findings: list[Finding] = field(default_factory=list[Finding])
    outcomes: list[Outcome] = field(default_factory=list[Outcome])
    schemas: int = 0
    formatted_files: int = 0
    rewritten: list[str] = field(default_factory=list[str])
    pairs: PairReport | None = None
    history_events: int = 0
    eval_history_events: int = 0

    def count(self, kind: str) -> int:
        """Return the number of examples or cases of ``kind``."""
        return sum(1 for outcome in self.outcomes if outcome.kind == kind)

    def library_files(self) -> int:
        """Return the number of files of the packages of the library that were checked."""
        return sum(
            1
            for outcome in self.outcomes
            if outcome.kind == "package-file" and outcome.path.startswith(LIBRARY_ROOT + "/")
        )

    def sorted_findings(self) -> list[Finding]:
        """Return the distinct findings in a stable order."""
        return sorted(
            set(self.findings),
            key=lambda f: (f.path, f.line or 0, f.pointer or "", f.code.value, f.message),
        )

    def summary(self) -> str:
        """Return the one-line summary of counts."""
        return (
            f"{len(self.sorted_findings())} findings; "
            f"{self.schemas} schemas, "
            f"{self.count('valid-example')} valid examples, "
            f"{self.count('invalid-example')} invalid examples, "
            f"{self.count('case')} cases, "
            f"{self.history_events} events of decide histories, "
            f"{self.eval_history_events} events of eval histories, "
            f"{self.formatted_files} formatted files, "
            f"{self.count('package-file')} package files, "
            f"{self.library_files()} library files"
            + (f", {self.pairs.summary()}" if self.pairs is not None else "")
        )

    def records(self) -> list[dict[str, JsonValue]]:
        """Return one result record per example and case."""
        return [outcome.as_record() for outcome in self.outcomes]


def _files(root: Path, report: Report) -> list[str] | None:
    try:
        return list_files(root)
    except RepositoryError as error:
        report.findings.append(Finding(".", Code.FILES_UNLISTABLE, str(error)))
        return None


def run_format(root: Path, *, rewrite: bool) -> Report:
    """Check the canonical form of every JSON and YAML file, rewriting first if asked."""
    report = Report()
    files = _files(root, report)
    for path in files or []:
        if not is_data(path):
            continue
        if rewrite and format_file(root, path):
            report.rewritten.append(path)
        report.formatted_files += 1
        report.findings.extend(check_file(root, path))
    return report


def run_check(root: Path) -> Report:
    """Run every check on the repository at ``root``."""
    report = run_format(root, rewrite=False)
    files = _files(root, Report())
    if files is None:
        return report
    schemas, findings, report.schemas = load_schemas(root, files)
    report.findings.extend(findings)
    table: DiagnosticTable | None = None
    table_problems: list[Finding] = []
    try:
        table = load_table(root)
    except TableError as error:
        table_problems = error.findings
    report.outcomes, findings = check_examples(root, files, schemas, table)
    report.findings.extend(findings)
    report.outcomes.extend(check_cases(root, files, schemas, table))
    report.findings.extend(check_pins(root, files))
    findings, report.history_events, report.eval_history_events = check_histories(
        root, files, schemas
    )
    report.findings.extend(findings)
    index, _ = load_index(root, schemas)
    report.outcomes.extend(check_packages(root, files, schemas, index, table))
    for outcome in report.outcomes:
        report.findings.extend(outcome.findings)
    report.pairs = check_normalisation_pairs(root, table)
    if report.pairs is not None:
        report.findings.extend(report.pairs.findings)
    # The table is only needed once there is something to diagnose; a table that exists
    # but is malformed is reported regardless.
    missing = any(problem.message.endswith("is missing") for problem in table_problems)
    if table_problems and (report.outcomes or not missing):
        report.findings.extend(table_problems)
    return report


def write_results(report: Report, target: Path) -> None:
    """Write the result records of ``report`` to ``target`` as canonical JSON."""
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report.records(), indent=2, ensure_ascii=False) + "\n"
    target.write_text(text, encoding="utf-8")
