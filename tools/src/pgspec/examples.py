"""Examples and conformance cases: validation against the schemas they are meant for."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from pgspec.config import (
    CASE_RESULTS_DIR,
    CASE_SCHEMA_PATH,
    CASES_ROOT,
    DATA_SUFFIXES,
    DIAGNOSTIC_CODE_PATTERN,
    DIAGNOSTICS_PATH,
    EXAMPLES_INVALID,
    EXAMPLES_VALID,
    INDEX_PATH,
    SCHEMA_SUFFIX,
    SIDECAR_SUFFIX,
)
from pgspec.diagnostics import Diagnostic, DiagnosticTable
from pgspec.documents import DocumentError, JsonValue, load_document, pointer_of
from pgspec.findings import Code, Finding
from pgspec.schemas import SchemaSet

_CODE = re.compile(DIAGNOSTIC_CODE_PATTERN)


@dataclass
class Outcome:
    """What was expected and what happened for one example or case."""

    kind: str
    path: str
    schema: str | None = None
    expected: list[Diagnostic] = field(default_factory=list[Diagnostic])
    actual: list[Diagnostic] = field(default_factory=list[Diagnostic])
    findings: list[Finding] = field(default_factory=list[Finding])
    # Why the comparison with the schema did not take place; ``None`` when it did.
    unevaluated: str | None = None

    def as_record(self) -> dict[str, JsonValue]:
        """Return the outcome as one result record."""
        expected: list[JsonValue] = [diagnostic.as_record() for diagnostic in self.expected]
        actual: list[JsonValue] = [
            {**diagnostic.as_record(), "message": diagnostic.message} for diagnostic in self.actual
        ]
        codes: list[JsonValue] = [*sorted({finding.code.value for finding in self.findings})]
        record: dict[str, JsonValue] = {
            "kind": self.kind,
            "path": self.path,
            "schema": self.schema,
            "expected": expected,
            "actual": actual,
            "findings": codes,
            "verdict": "fail" if self.findings else "pass",
        }
        if self.unevaluated is not None:
            # Nothing was compared, so the record is neither a pass nor a failure of the
            # example, whatever findings stand beside it.
            record["verdict"] = "unevaluated"
            record["reason"] = self.unevaluated
        return record


@dataclass
class Index:
    """The example index: which schema the examples of each directory are checked against."""

    schemas: dict[str, str] = field(default_factory=dict[str, str])
    # Directory names the index lists without a usable schema, each with what is wrong.
    unusable: dict[str, str] = field(default_factory=dict[str, str])


def load_index(root: Path, schemas: SchemaSet) -> tuple[Index, list[Finding]]:
    """Load the example index: example directory name to schema path. Missing means empty."""
    path = root / INDEX_PATH
    index = Index()
    if not path.is_file():
        return index, []
    try:
        data = load_document(path)
    except DocumentError as error:
        return index, [error.finding(INDEX_PATH)]
    if not isinstance(data, dict):
        message = "the index must be an object of example directory name to schema path"
        return index, [Finding(INDEX_PATH, Code.INDEX_INVALID, message, pointer="")]
    findings: list[Finding] = []
    for name, target in data.items():
        if isinstance(target, str) and target in schemas.schemas:
            index.schemas[name] = target
        else:
            named = target if isinstance(target, str) else repr(target)
            index.unusable[name] = f"{named} is not a valid schema file of this repository"
            message = f"{target!r} is not a valid schema file of this repository"
            findings.append(
                Finding(INDEX_PATH, Code.INDEX_INVALID, message, pointer=pointer_of([name]))
            )
    return index, findings


def _parse_sidecar(root: Path, path: str) -> tuple[list[Diagnostic], list[Finding]]:
    try:
        data = load_document(root / path)
    except DocumentError as error:
        return [], [error.finding(path)]
    if not isinstance(data, list) or not data:
        message = "must be a non-empty array of {code, pointer}"
        return [], [Finding(path, Code.SIDECAR_INVALID, message, pointer="")]
    expected: list[Diagnostic] = []
    findings: list[Finding] = []
    for position, entry in enumerate(data):
        code = entry.get("code") if isinstance(entry, dict) else None
        pointer = entry.get("pointer") if isinstance(entry, dict) else None
        if (
            isinstance(entry, dict)
            and set(entry) == {"code", "pointer"}
            and isinstance(code, str)
            and _CODE.match(code)
            and isinstance(pointer, str)
            and (pointer == "" or pointer.startswith("/"))
        ):
            expected.append(Diagnostic(pointer, code))
        else:
            message = "must be {code, pointer} with a diagnostic code and a JSON pointer"
            findings.append(Finding(path, Code.SIDECAR_INVALID, message, pointer=f"/{position}"))
    return sorted(set(expected)), findings


def _describe(diagnostic: Diagnostic) -> str:
    return f"{diagnostic.code} {diagnostic.message}".rstrip()


def _compare(outcome: Outcome) -> None:
    expected = {(d.pointer, d.code) for d in outcome.expected}
    actual = {(d.pointer, d.code) for d in outcome.actual}
    for diagnostic in outcome.expected:
        if (diagnostic.pointer, diagnostic.code) not in actual:
            message = f"expected diagnostic {diagnostic.code} was not produced here"
            outcome.findings.append(
                Finding(outcome.path, Code.DIAGNOSTIC_MISSING, message, pointer=diagnostic.pointer)
            )
    for diagnostic in outcome.actual:
        if (diagnostic.pointer, diagnostic.code) not in expected:
            message = f"diagnostic not listed in the sidecar: {_describe(diagnostic)}"
            outcome.findings.append(
                Finding(
                    outcome.path, Code.DIAGNOSTIC_UNEXPECTED, message, pointer=diagnostic.pointer
                )
            )


_NO_TABLE = f"the diagnostics table {DIAGNOSTICS_PATH} could not be loaded"
_NOTHING_TO_COMPARE = "there is nothing to compare the diagnostics with"


def _evaluate(
    outcome: Outcome, root: Path, files: set[str], schemas: SchemaSet, table: DiagnosticTable
) -> None:
    """Validate the file of ``outcome`` against its schema and compare with what is expected.

    Wherever the comparison cannot take place, ``outcome.unevaluated`` says why.
    """
    path = outcome.path
    sidecar = path + SIDECAR_SUFFIX
    invalid = outcome.kind == "invalid-example"
    missing = invalid and sidecar not in files
    if missing:
        message = f"an invalid example needs the sidecar {sidecar.rsplit('/', 1)[-1]}"
        outcome.findings.append(Finding(path, Code.SIDECAR_MISSING, message))
    elif invalid:
        outcome.expected, problems = _parse_sidecar(root, sidecar)
        outcome.findings.extend(problems)
    if outcome.schema is None or outcome.unevaluated is not None:
        return
    try:
        instance = load_document(root / path)
    except DocumentError as error:
        outcome.findings.append(error.finding(path))
        outcome.unevaluated = "the file cannot be read as JSON data"
        return
    outcome.actual = schemas.diagnose(outcome.schema, instance, table)
    if not invalid:
        rejected = Code.CASE_INVALID if outcome.kind == "case" else Code.VALID_EXAMPLE_REJECTED
        outcome.findings.extend(
            Finding(path, rejected, _describe(diagnostic), pointer=diagnostic.pointer)
            for diagnostic in outcome.actual
        )
    elif not outcome.actual:
        message = "an invalid example must fail validation, but it is valid"
        outcome.findings.append(Finding(path, Code.INVALID_EXAMPLE_ACCEPTED, message))
    elif outcome.expected:
        _compare(outcome)
    else:
        state = "missing" if missing else "malformed"
        outcome.unevaluated = f"the sidecar is {state}: {_NOTHING_TO_COMPARE}"


def _is_data(path: str) -> bool:
    return path.endswith(DATA_SUFFIXES) and not path.endswith(SIDECAR_SUFFIX)


def check_examples(
    root: Path, files: list[str], schemas: SchemaSet, table: DiagnosticTable | None
) -> tuple[list[Outcome], list[Finding]]:
    """Check every example; return one outcome per example and the findings beside them."""
    index, findings = load_index(root, schemas)
    known = set(files)
    outcomes: list[Outcome] = []
    for kind, base in (("valid-example", EXAMPLES_VALID), ("invalid-example", EXAMPLES_INVALID)):
        for path in files:
            if not path.startswith(base + "/"):
                continue
            if path.endswith(SIDECAR_SUFFIX):
                if kind == "valid-example" or path.removesuffix(SIDECAR_SUFFIX) not in known:
                    message = "sidecar without an invalid example beside it"
                    findings.append(Finding(path, Code.SIDECAR_ORPHAN, message))
                continue
            if not _is_data(path):
                continue
            parts = path.removeprefix(base + "/").split("/")
            name = parts[0] if len(parts) > 1 else None
            outcome = Outcome(kind, path, None if name is None else index.schemas.get(name))
            if outcome.schema is None:
                message = (
                    f"example directory {name!r} is not in {INDEX_PATH}"
                    if name is not None
                    else "an example must be in a directory named after its schema"
                )
                outcome.findings.append(Finding(path, Code.EXAMPLE_UNINDEXED, message))
                outcome.unevaluated = index.unusable.get(name or "", message)
            if table is None:
                outcome.unevaluated = _NO_TABLE
            else:
                _evaluate(outcome, root, known, schemas, table)
            outcomes.append(outcome)
    return outcomes, findings


def _is_case(path: str) -> bool:
    parts = path.split("/")
    return (
        parts[0] == CASES_ROOT
        and _is_data(path)
        and not path.endswith(SCHEMA_SUFFIX)
        and CASE_RESULTS_DIR not in parts[1:-1]
    )


def check_cases(
    root: Path, files: list[str], schemas: SchemaSet, table: DiagnosticTable | None
) -> list[Outcome]:
    """Check every conformance case against the case schema.

    The cases are found first, so that none drops out of the check because something it
    needs is absent: a case that cannot be checked is a finding and is still counted.
    """
    unusable: str | None = None
    if CASE_SCHEMA_PATH not in files:
        unusable = f"{CASE_SCHEMA_PATH} is missing"
    elif CASE_SCHEMA_PATH not in schemas.schemas:
        unusable = f"{CASE_SCHEMA_PATH} is not a valid schema"
    outcomes: list[Outcome] = []
    for path in files:
        if not _is_case(path):
            continue
        outcome = Outcome("case", path, CASE_SCHEMA_PATH)
        if unusable is not None:
            outcome.unevaluated = unusable
            message = f"cannot be checked: {unusable}"
            outcome.findings.append(Finding(path, Code.CASE_INVALID, message))
        elif table is None:
            outcome.unevaluated = _NO_TABLE
        else:
            _evaluate(outcome, root, set(files), schemas, table)
        outcomes.append(outcome)
    return outcomes
