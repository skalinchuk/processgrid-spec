"""The files the tools generate: the assignability cases, the result file and the report.

`pgspec generate` writes them; `scripts/verify.sh` writes them again into an empty
directory and fails when they differ from the committed ones. Each depends only on files
of the repository, so the same tree always gives the same text: there is no timestamp,
and everything is in a fixed order.
"""

import difflib
import json
from dataclasses import dataclass, field
from pathlib import Path

from pgspec import __version__
from pgspec.api import CONTRACT_PATH, load_contract
from pgspec.config import (
    CASE_RESULTS_PATH,
    CASE_SCHEMA_PATH,
    CASE_SUITE_ROOT,
    COVERAGE_PATH,
    DATA_SUFFIXES,
    DIAGNOSTICS_PATH,
    SPEC_VERSION,
)
from pgspec.conformance import Entry, entry_for, result_document
from pgspec.coverage import (
    OperationCases,
    SuiteCase,
    coverage_report,
    engine_tested_rules,
    host_citations,
    host_rule_definitions,
    host_rule_problems,
    host_rules_section,
    miscited_rules,
    operations_section,
    rule_citing_types,
    rule_identifiers,
    undercited_operations,
    unexplained_codes,
    unreachable_schema_codes,
)
from pgspec.diagnostics import load_table
from pgspec.documents import DocumentError, JsonValue, load_document, load_yaml, read_text
from pgspec.http_cases import operation_outcomes
from pgspec.pairs import CASES_DIRECTORY, ID_PREFIX, PAIRS_DIRECTORY, generate_pair_cases
from pgspec.repo import list_files
from pgspec.schemas import load_schemas

REGISTRY_PATH = "schemas/common/diagnostic-codes.json"
SEMANTICS_ROOT = "semantics"
HOST_ROOT = "semantics/host"
# How much of a difference a failed comparison shows.
_DIFF_LINES = 40


class GenerationError(Exception):
    """The repository holds something the generated files cannot be built from."""


@dataclass
class Generated:
    """The text of every generated file by its path, and the committed ones it replaces."""

    files: dict[str, str] = field(default_factory=dict[str, str])
    stale: list[str] = field(default_factory=list[str])
    # The rules of the host: how many there are, how many cases cite, and how many
    # are tested by an engine of its own.
    host_rules: tuple[int, int, int] = (0, 0, 0)
    # The operations of the control API, each with a case that succeeds and one that fails.
    operations: int = 0


def is_generated_case(path: str) -> bool:
    """Whether ``path`` is the place of a generated assignability case."""
    name = path.rsplit("/", 1)[-1]
    return path.startswith(CASES_DIRECTORY + "/") and name.startswith(ID_PREFIX)


def _suite(root: Path, files: list[str], pair_cases: dict[str, str] | None) -> list[SuiteCase]:
    """Return the cases of the suite: those committed by hand and the generated ones.

    Without the pairs, ``pair_cases`` is ``None`` and the committed generated cases stand.
    """
    texts: dict[str, JsonValue] = {}
    for path in files:
        if not path.startswith(CASE_SUITE_ROOT + "/") or not path.endswith(DATA_SUFFIXES):
            continue
        if pair_cases is not None and is_generated_case(path):
            continue
        try:
            texts[path] = load_document(root / path)
        except DocumentError as error:
            raise GenerationError(f"{path}: {error.message}") from error
    for path, text in (pair_cases or {}).items():
        texts[path] = load_yaml(text)
    cases: list[SuiteCase] = []
    for path, document in sorted(texts.items()):
        if not isinstance(document, dict) or not isinstance(document.get("id"), str):
            raise GenerationError(f"{path}: a case is an object with an `id`")
        cases.append(SuiteCase(str(document["id"]), path, document))
    return cases


def _operations(root: Path, files: list[str], cases: list[SuiteCase]) -> dict[str, OperationCases]:
    """Map every operation of the control API to the http cases that send a request to it.

    A tree without the contract has no operations. An operation without a case that expects
    a success (2xx) in response to it, or without one that expects a failure (4xx or 5xx),
    is an error.
    """
    if CONTRACT_PATH not in files:
        return {}
    contract, findings = load_contract(root, files)
    if contract is None:
        raise GenerationError(f"{CONTRACT_PATH}: {findings[0].message}")
    operations = {op.operation_id: OperationCases() for op in contract.operations}
    for case in cases:
        if case.kind != "http":
            continue
        for operation, status in operation_outcomes(contract, case.document):
            entry = operations.setdefault(operation, OperationCases())
            if case.identifier not in entry.cases:
                entry.cases.append(case.identifier)
            outcome = None
            if status is not None and status // 100 == 2:
                outcome = entry.successes
            elif status is not None and status // 100 in (4, 5):
                outcome = entry.failures
            if outcome is not None and case.identifier not in outcome:
                outcome.append(case.identifier)
    undercited = undercited_operations(operations)
    if undercited:
        raise GenerationError(
            f"{CONTRACT_PATH}: every operation needs an http case that succeeds and one that "
            "fails; " + ", ".join(undercited)
        )
    return operations


def _require_reasons(
    cases: list[SuiteCase], codes: dict[str, dict[str, JsonValue]], unreachable: dict[str, str]
) -> None:
    """Fail unless every code of the control API without a case has a written reason."""
    unexplained = unexplained_codes(cases, codes, unreachable)
    if unexplained:
        raise GenerationError(f"{REGISTRY_PATH}: " + "; ".join(unexplained))


def generate(root: Path) -> Generated:
    """Return the generated files of the repository at ``root``."""
    files = list_files(root)
    generated = Generated()
    # The pairs are the source of the generated cases. A tree without them, such as a copy
    # of the repository whose spikes were replaced, keeps its committed generated cases.
    pair_cases = generate_pair_cases(root) if (root / PAIRS_DIRECTORY).is_dir() else None
    if pair_cases is not None:
        generated.files.update(pair_cases)
        generated.stale = sorted(
            path for path in files if is_generated_case(path) and path not in pair_cases
        )
    cases = _suite(root, files, pair_cases)
    schemas, _findings, _count = load_schemas(root, files)
    table = load_table(root)
    entries: dict[str, Entry] = {}
    for case in cases:
        problems = schemas.diagnose(CASE_SCHEMA_PATH, case.document, table)
        if problems:
            message = "the case does not validate against the case schema"
            entries[case.identifier] = Entry(case.identifier, "error", message=message)
        else:
            entries[case.identifier] = entry_for(case.identifier, case.document, schemas, table)
    results = result_document(list(entries.values()), SPEC_VERSION, __version__)
    generated.files[CASE_RESULTS_PATH] = json.dumps(results, indent=2, ensure_ascii=False) + "\n"
    registry = load_document(root / REGISTRY_PATH)
    codes = registry.get("codes") if isinstance(registry, dict) else None
    if not isinstance(codes, dict):
        raise GenerationError(f"{REGISTRY_PATH}: the registry has no `codes`")
    typed_codes = {code: entry for code, entry in codes.items() if isinstance(entry, dict)}
    chapters = {
        path: read_text(root / path)
        for path in files
        if path.startswith(SEMANTICS_ROOT + "/") and path.endswith(".md")
    }
    codes_of_keywords = load_document(root / DIAGNOSTICS_PATH)
    keywords = codes_of_keywords.get("keywords") if isinstance(codes_of_keywords, dict) else None
    fallback = codes_of_keywords.get("fallback") if isinstance(codes_of_keywords, dict) else None
    if not isinstance(keywords, dict) or not isinstance(fallback, str):
        raise GenerationError(f"{DIAGNOSTICS_PATH}: the table has no `keywords` or `fallback`")
    manifest_schemas = [
        schema for path, schema in schemas.schemas.items() if path.startswith("schemas/")
    ]
    unreachable = unreachable_schema_codes(
        {str(k): str(v) for k, v in keywords.items()}, fallback, list(manifest_schemas)
    )
    _require_reasons(cases, typed_codes, unreachable)
    operations = _operations(root, files, cases)
    generated.operations = len(operations)
    report = coverage_report(cases, entries, typed_codes, rule_identifiers(chapters), unreachable)
    report += "\n" + _host_rules(chapters, cases, generated)
    section = operations_section(operations)
    if section:
        report += "\n" + section
    generated.files[COVERAGE_PATH] = report
    return generated


def _host_rules(chapters: dict[str, str], cases: list[SuiteCase], generated: Generated) -> str:
    """The section of the report on the rules of the host, once every rule is accounted for.

    Every rule is cited by a case of a type that can show it, or listed with its reason as
    engine-tested; and no case cites a rule its type cannot show.
    """
    host_chapters = {
        path: text for path, text in chapters.items() if path.startswith(HOST_ROOT + "/")
    }
    host_rules, malformed = host_rule_definitions(chapters)
    engine_tested = engine_tested_rules(host_chapters)
    shown_by = rule_citing_types(host_chapters)
    citing = host_citations(cases, shown_by.types)
    unaccounted = (
        malformed
        + host_rule_problems(host_rules, engine_tested, citing, shown_by)
        + miscited_rules(cases, host_rules, shown_by.types)
    )
    if unaccounted:
        raise GenerationError("; ".join(unaccounted))
    cited = sum(1 for rule in host_rules if rule in citing)
    generated.host_rules = (len(host_rules), cited, len(host_rules) - cited)
    return host_rules_section(host_rules, engine_tested, citing)


def write(generated: Generated, target: Path, *, remove_stale: bool) -> list[str]:
    """Write the generated files under ``target``; return the paths that changed."""
    changed: list[str] = []
    for path, text in sorted(generated.files.items()):
        destination = target / path
        if destination.is_file() and destination.read_text(encoding="utf-8") == text:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
        changed.append(path)
    if remove_stale:
        for path in generated.stale:
            (target / path).unlink(missing_ok=True)
            changed.append(path)
    return changed


def differences(generated: Generated, root: Path) -> list[str]:
    """Return one line for every generated file that the repository does not hold as written.

    A file that differs is followed by a unified diff of at most a few lines, so that a
    failure shows where; a committed generated case that the generator no longer writes
    is named as stale.
    """
    lines: list[str] = []
    for path, text in sorted(generated.files.items()):
        committed = root / path
        if not committed.is_file():
            lines.append(f"{path}: missing; run pgspec generate")
            continue
        current = committed.read_text(encoding="utf-8")
        if current == text:
            continue
        lines.append(f"{path}: differs from what the generator writes; run pgspec generate")
        diff = difflib.unified_diff(
            current.splitlines(),
            text.splitlines(),
            f"{path} (committed)",
            f"{path} (generated)",
            lineterm="",
        )
        lines.extend(f"    {line}" for line in list(diff)[:_DIFF_LINES])
    lines.extend(f"{path}: stale, the generator no longer writes it" for path in generated.stale)
    return lines
