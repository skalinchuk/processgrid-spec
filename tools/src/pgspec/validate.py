"""`pgspec validate`: documents outside the repository, checked against its schemas.

Each file is read as JSON data, exactly as the checker reads the files of the repository,
and validated against one schema: the schema of its `kind` (the envelope when it names
none), the schema of a kind given on the command line, or a schema file given by its path.
The outcome is a report of diagnostics in the format of the specification — code,
severity, message and JSON pointer — and nothing else: the static rules beyond schema
validity are checked by an engine.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from pgspec.conformance import KIND_SCHEMAS, schema_of
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import DocumentError, JsonValue, load_document
from pgspec.schemas import SchemaSet

# The version of the report format; a change that a reader must know of raises it.
REPORT_FORMAT_VERSION = 1


class SelectionError(Exception):
    """A kind or schema named on the command line that selects no schema."""


def kind_schema(kind: str) -> str:
    """Return the schema of the manifest kind ``kind``; raise when there is no such kind."""
    if kind not in KIND_SCHEMAS:
        raise SelectionError(
            f"no manifest kind {kind!r}; the kinds are " + ", ".join(sorted(KIND_SCHEMAS))
        )
    return KIND_SCHEMAS[kind]


def schema_path(name: str, schemas: SchemaSet) -> str:
    """Return the schema file ``name`` names, as a path of the repository."""
    path = re.sub(r"^\./", "", name)
    if path not in schemas.schemas:
        raise SelectionError(f"no schema {name!r} in the repository")
    return path


@dataclass
class FileReport:
    """The outcome for one file: the schema it was validated against and its diagnostics."""

    path: str
    schema: str | None
    diagnostics: list[dict[str, JsonValue]] = field(default_factory=list[dict[str, JsonValue]])

    def as_record(self) -> dict[str, JsonValue]:
        """Return the report of the file as plain data."""
        diagnostics: list[JsonValue] = list(self.diagnostics)
        return {
            "path": self.path,
            "schema": self.schema,
            "valid": not self.diagnostics,
            "diagnostics": diagnostics,
        }


def validate_file(
    path: Path, schema: str | None, schemas: SchemaSet, table: DiagnosticTable
) -> FileReport:
    """Read the file at ``path`` and validate it against ``schema``, or that of its kind."""
    try:
        document = load_document(path)
    except DocumentError as error:
        record: dict[str, JsonValue] = {
            "code": error.code.value,
            "severity": "error",
            "message": error.message,
            "pointer": error.pointer or "",
        }
        if error.line is not None:
            record["line"] = error.line
        return FileReport(str(path), None, [record])
    selected = schema or schema_of(document)
    report = FileReport(str(path), selected)
    for diagnostic in schemas.diagnose(selected, document, table):
        found: dict[str, JsonValue] = {
            "code": diagnostic.code,
            "severity": "error",
            "message": diagnostic.message or "the value violates its schema",
            "pointer": diagnostic.pointer,
        }
        if diagnostic.expected is not None:
            found["expected"] = diagnostic.expected
        if diagnostic.fix is not None:
            found["fix"] = diagnostic.fix
        report.diagnostics.append(found)
    report.diagnostics.sort(key=lambda d: (str(d["pointer"]), str(d["code"])))
    return report


def report_document(files: list[FileReport]) -> dict[str, JsonValue]:
    """Return the whole report: the format version, the verdict and one entry per file."""
    entries: list[JsonValue] = [file.as_record() for file in files]
    return {
        "formatVersion": REPORT_FORMAT_VERSION,
        "valid": all(not file.diagnostics for file in files),
        "files": entries,
    }


def render_text(files: list[FileReport]) -> list[str]:
    """Return one line per diagnostic, ``path#pointer: CODE message``, and a summary."""
    lines = [
        f"{file.path}#{d['pointer']}: {d['code']} {d['message']}"
        for file in files
        for d in file.diagnostics
    ]
    invalid = sum(1 for file in files if file.diagnostics)
    count = sum(len(file.diagnostics) for file in files)
    lines.append(f"pgspec validate: {count} diagnostics; {len(files)} files, {invalid} invalid")
    return lines
